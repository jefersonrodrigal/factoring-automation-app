"""Serviço de importação e sincronização de Contas a Receber.

Orquestra: permissão -> bloqueio de concorrência -> controle de reprocessamento
(hash do arquivo) -> leitura pelo conector -> validação e duplicidades -> gravação
em lotes transacionais (parcial: registros válidos são gravados, inválidos vão para
o relatório) -> checkpoint -> confirmação ao ERP -> relatório.

Depende somente de portas do domínio (``ErpConnector``, ``FinancialImportUnitOfWork``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from factoring_automation.application.dto.import_report import ImportReport
from factoring_automation.core.logger import get_logger
from factoring_automation.domain.exceptions import (
    AlreadyImportedError,
    ErpIntegrationError,
    ImportInProgressError,
    MissingReferenceDataError,
)
from factoring_automation.domain.finance import (
    IssueSeverity,
    RecordIssue,
    diff_financial,
)
from factoring_automation.domain.finance.import_run import ImportCounters, ImportOutcome
from factoring_automation.domain.policies import ensure_can_import, resolve_internal_status

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from uuid import UUID

    from factoring_automation.domain.finance import FinancialTitle, ParsedRecord
    from factoring_automation.domain.finance.import_run import Actor, ImportSource
    from factoring_automation.domain.interfaces import (
        ErpConnector,
        FinancialImportUnitOfWork,
    )

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """Parâmetros operacionais."""

    chunk_size: int = 500
    lock_ttl_seconds: int = 3600
    reprocess: bool = False


@dataclass(slots=True)
class _Pending:
    """Registro válido aguardando gravação."""

    record: ParsedRecord
    title: FinancialTitle


@dataclass(slots=True)
class _RunState:
    run_id: UUID
    source: ImportSource
    counters: ImportCounters = field(default_factory=ImportCounters)
    seen: dict[str, str] = field(default_factory=dict)  # chave -> hash do registro
    pending: list[_Pending] = field(default_factory=list)
    issues: list[RecordIssue] = field(default_factory=list)


class ImportReceivablesService:
    """Importa títulos de qualquer ``ErpConnector`` para a base local."""

    def __init__(
        self,
        uow_factory: Callable[[], FinancialImportUnitOfWork],
        options: ImportOptions | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._options = options or ImportOptions()

    # --- API pública ------------------------------------------------------------
    def run(self, connector: ErpConnector, actor: Actor) -> ImportReport:
        """Executa a importação e devolve o relatório.

        Raises:
            PermissionDeniedError: perfil sem permissão.
            ImportInProgressError: outra execução no mesmo escopo.
            AlreadyImportedError: arquivo já importado e reprocessamento não solicitado.
        """
        ensure_can_import(actor.role)
        source = connector.source
        lock_name = f"erp-import:{source.scope}"
        owner = uuid.uuid4().hex
        with self._uow_factory() as uow:
            if not uow.import_locks.acquire(lock_name, owner, self._options.lock_ttl_seconds):
                raise ImportInProgressError(
                    f"Já existe importação em andamento para o escopo {source.scope!r}."
                )
            uow.commit()
        try:
            return self._run_locked(connector, actor, source)
        finally:
            with self._uow_factory() as uow:
                uow.import_locks.release(lock_name, owner)
                uow.commit()

    def load_report(self, run_id: UUID) -> ImportReport:
        """Relatório de uma execução passada, a partir do histórico."""
        with self._uow_factory() as uow:
            info = uow.import_runs.get_info(run_id)
            issues = tuple(uow.import_runs.list_issues(run_id))
        return ImportReport.from_run(info, issues)

    # --- Execução -----------------------------------------------------------------
    def _run_locked(
        self, connector: ErpConnector, actor: Actor, source: ImportSource
    ) -> ImportReport:
        with self._uow_factory() as uow:
            previous = (
                uow.import_runs.find_successful_by_hash(source.sha256) if source.sha256 else None
            )
            if previous is not None and not self._options.reprocess:
                raise AlreadyImportedError(source.sha256 or "", previous)
            run_id = uow.import_runs.start(source, actor, reprocess_of=previous)
            checkpoint = uow.checkpoints.get(source.scope)
            uow.commit()
        if previous is not None:
            logger.info("Reprocessamento da execução %s (nova execução %s).", previous, run_id)

        state = _RunState(run_id=run_id, source=source)
        error_message: str | None = None
        outcome: ImportOutcome
        try:
            for record in connector.iter_records(checkpoint):
                self._classify(state, record)
                if len(state.pending) >= self._options.chunk_size:
                    self._flush(state)
            self._flush(state)
        except ErpIntegrationError as exc:
            self._flush(state)
            outcome, error_message = ImportOutcome.FAILED, str(exc)
            logger.error("Importação %s interrompida: %s", run_id, exc)
        else:
            has_problems = state.counters.invalid or state.counters.duplicated
            outcome = ImportOutcome.PARTIAL if has_problems else ImportOutcome.SUCCEEDED

        new_checkpoint = (
            connector.next_checkpoint() if outcome is not ImportOutcome.FAILED else None
        )
        with self._uow_factory() as uow:
            if new_checkpoint is not None:
                uow.checkpoints.save(source.scope, new_checkpoint, run_id)
            uow.import_runs.finish(
                run_id,
                outcome=outcome,
                counters=state.counters,
                checkpoint=new_checkpoint,
                error_message=error_message,
            )
            uow.commit()

        if outcome is not ImportOutcome.FAILED:
            try:
                connector.acknowledge()
            except ErpIntegrationError as exc:
                logger.error("Dados gravados, mas a confirmação ao ERP falhou: %s", exc)
                self._record_issues(
                    state,
                    [
                        RecordIssue(
                            "erp_ack_failed",
                            f"Confirmação ao ERP falhou: {exc}",
                            severity=IssueSeverity.WARNING,
                        )
                    ],
                    count_errors=False,
                )
        report = self.load_report(run_id)
        logger.info(
            "Importação %s concluída: %s %s", run_id, outcome.value, state.counters.as_dict()
        )
        return report

    def _classify(self, state: _RunState, record: ParsedRecord) -> None:
        counters = state.counters
        if record.is_blank:
            counters.blank_lines += 1
            return
        counters.received += 1
        state.issues.extend(i for i in record.issues if not i.is_error)
        counters.warnings += sum(1 for i in record.issues if not i.is_error)
        if not record.is_valid or record.title is None:
            counters.invalid += 1
            errors = [i for i in record.issues if i.is_error]
            counters.errors += len(errors)
            state.issues.extend(errors)
            return
        title = record.title
        key = title.key.external_id
        if key in state.seen:
            counters.duplicated += 1
            counters.errors += 1
            same = state.seen[key] == title.record_hash
            state.issues.append(
                RecordIssue(
                    "duplicate_in_source",
                    "Título repetido na mesma importação"
                    + (
                        " (conteúdo idêntico)."
                        if same
                        else " com valores divergentes; "
                        "apenas a primeira ocorrência foi considerada."
                    ),
                    location=record.location,
                    title_key=key,
                )
            )
            return
        state.seen[key] = title.record_hash
        counters.valid += 1
        state.pending.append(_Pending(record, title))

    # --- Gravação -------------------------------------------------------------------
    def _flush(self, state: _RunState) -> None:
        pending, state.pending = state.pending, []
        issues, state.issues = state.issues, []
        if pending:
            try:
                outcomes = self._persist(state, pending)
            except Exception:
                logger.warning("Lote com falha de gravação; reprocessando registro a registro.")
                outcomes = []
                for item in pending:
                    try:
                        outcomes.extend(self._persist(state, [item]))
                    except Exception as exc:
                        outcomes.append(("failed", self._persist_issue(item, exc)))
            for kind, issue in outcomes:
                if issue is not None:
                    issues.append(issue)
                if kind == "failed":
                    state.counters.valid -= 1
                    state.counters.invalid += 1
                    state.counters.errors += 1
                else:
                    setattr(state.counters, kind, getattr(state.counters, kind) + 1)
        self._record_issues(state, issues, count_errors=False)

    def _persist(
        self, state: _RunState, items: Iterable[_Pending]
    ) -> list[tuple[str, RecordIssue | None]]:
        outcomes: list[tuple[str, RecordIssue | None]] = []
        with self._uow_factory() as uow:
            for item in items:
                title = item.title
                stored = uow.titles.get(title.key)
                if stored is None:
                    try:
                        uow.titles.insert(
                            title,
                            status=resolve_internal_status(None, title.status),
                            run_id=state.run_id,
                            source=state.source,
                        )
                    except MissingReferenceDataError as exc:
                        outcomes.append(("failed", self._persist_issue(item, exc)))
                        continue
                    outcomes.append(("new", None))
                elif stored.record_hash == title.record_hash:
                    outcomes.append(("unchanged", None))
                else:
                    status = resolve_internal_status(stored.status, title.status)
                    uow.titles.update(
                        title,
                        status=status,
                        change=diff_financial(stored, title, status),
                        run_id=state.run_id,
                        source=state.source,
                    )
                    outcomes.append(("updated", None))
            uow.commit()
        return outcomes

    @staticmethod
    def _persist_issue(item: _Pending, exc: Exception) -> RecordIssue:
        code = (
            "missing_reference_data"
            if isinstance(exc, MissingReferenceDataError)
            else ("persistence_error")
        )
        return RecordIssue(
            code,
            str(exc),
            location=item.record.location,
            title_key=item.title.key.external_id,
        )

    def _record_issues(
        self, state: _RunState, issues: list[RecordIssue], *, count_errors: bool
    ) -> None:
        if not issues:
            return
        if count_errors:
            state.counters.errors += sum(1 for i in issues if i.is_error)
        with self._uow_factory() as uow:
            uow.import_runs.add_issues(state.run_id, issues)
            uow.commit()
