"""Implementações SQLAlchemy das portas da integração financeira."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from factoring_automation.domain.enums import AuditAction, ProcessingStatus, ProcessingType
from factoring_automation.domain.exceptions import (
    MissingCustomerNameError,
    UnknownCompanyError,
)
from factoring_automation.domain.finance import (
    RecordIssue,
    RecordLocation,
    StoredTitle,
    TitleKey,
)
from factoring_automation.domain.finance.import_run import (
    ImportCounters,
    ImportOutcome,
    ImportRunInfo,
    ImportSource,
)
from factoring_automation.infrastructure.persistence.exceptions import EntityNotFoundError
from factoring_automation.infrastructure.persistence.models import (
    AuditLog,
    Company,
    Customer,
    ErpImportBatch,
    ErpImportIssue,
    FinancialChangeLog,
    ImportLock,
    ProcessingRun,
    Receivable,
    SyncCheckpoint,
)
from factoring_automation.infrastructure.persistence.types import utcnow

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.orm import Session

    from factoring_automation.domain.enums import ReceivableStatus
    from factoring_automation.domain.finance import FinancialChange, FinancialTitle
    from factoring_automation.domain.finance.import_run import Actor


class SqlAlchemyTitleStore:
    """Títulos sincronizados em ``receivables`` + rastro em ``financial_change_logs``."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _find(self, key: TitleKey) -> Receivable | None:
        stmt = (
            select(Receivable)
            .join(Company, Receivable.company_id == Company.id)
            .where(
                Company.erp_company_code == key.company_code,
                Receivable.erp_external_id == key.external_id,
            )
        )
        return self.session.scalars(stmt).one_or_none()

    def get(self, key: TitleKey) -> StoredTitle | None:
        """Situação local do título."""
        receivable = self._find(key)
        if receivable is None:
            return None
        return StoredTitle(
            receivable_id=receivable.id,
            key=key,
            original_amount=receivable.original_amount,
            open_balance=receivable.open_balance,
            status=receivable.status,
            erp_status=receivable.erp_status,
            record_hash=receivable.erp_record_hash,
        )

    def _company(self, code: str) -> Company:
        company = self.session.scalars(
            select(Company).where(Company.erp_company_code == code)
        ).one_or_none()
        if company is None:
            raise UnknownCompanyError(
                f"Empresa do ERP {code!r} não cadastrada (companies.erp_company_code)."
            )
        return company

    def _customer(self, company: Company, title: FinancialTitle) -> Customer:
        customer = None
        if title.erp_customer_code:
            customer = self.session.scalars(
                select(Customer).where(
                    Customer.company_id == company.id,
                    Customer.erp_customer_id == title.erp_customer_code,
                )
            ).one_or_none()
        if customer is None:
            customer = self.session.scalars(
                select(Customer).where(
                    Customer.company_id == company.id,
                    Customer.cnpj == title.customer_document,
                )
            ).one_or_none()
        if customer is None:
            if not title.customer_name:
                raise MissingCustomerNameError(
                    f"Cliente {title.erp_customer_code or title.customer_document} não "
                    "cadastrado e sem razão social disponível."
                )
            customer = Customer(
                company_id=company.id,
                erp_customer_id=title.erp_customer_code,
                name=title.customer_name,
                cnpj=title.customer_document,
            )
            self.session.add(customer)
            self.session.flush()
        return customer

    @staticmethod
    def _apply(
        receivable: Receivable,
        title: FinancialTitle,
        status: ReceivableStatus,
        run_id: UUID,
        source: ImportSource,
    ) -> None:
        receivable.title_number = title.key.title_number
        receivable.invoice_number = title.invoice_number
        receivable.customer_cnpj = title.customer_document
        receivable.issue_date = title.issue_date
        receivable.due_date = title.due_date
        receivable.original_amount = title.original_amount
        receivable.open_balance = title.open_balance
        receivable.status = status
        receivable.erp_company_code = title.key.company_code
        receivable.erp_branch_code = title.key.branch_code
        receivable.erp_title_type = title.key.title_type
        receivable.erp_customer_code = title.erp_customer_code
        receivable.invoice_series = title.invoice_series
        receivable.installment_number = title.installment_number
        receivable.erp_status = title.erp_status
        receivable.erp_previous_status = title.erp_previous_status
        receivable.billing_reference = (
            dict(title.billing_reference) if title.billing_reference else None
        )
        receivable.source_identifiers = dict(title.source_identifiers) or None
        receivable.erp_updated_at = title.erp_updated_at
        receivable.erp_record_hash = title.record_hash
        receivable.erp_source = source.source_type.value
        receivable.last_import_batch_id = run_id
        receivable.last_synced_at = utcnow()

    def _log(
        self,
        receivable: Receivable,
        title: FinancialTitle,
        run_id: UUID,
        source: ImportSource,
        change: FinancialChange | None,
    ) -> None:
        self.session.add(
            FinancialChangeLog(
                receivable_id=receivable.id,
                batch_id=run_id,
                erp_title_key=title.key.external_id,
                source_type=source.source_type,
                previous_original_amount=change.previous_original_amount if change else None,
                new_original_amount=title.original_amount,
                previous_open_balance=change.previous_open_balance if change else None,
                new_open_balance=title.open_balance,
                previous_erp_status=change.previous_erp_status if change else None,
                new_erp_status=title.erp_status,
                previous_status=change.previous_status if change else None,
                new_status=receivable.status,
            )
        )

    def insert(
        self,
        title: FinancialTitle,
        *,
        status: ReceivableStatus,
        run_id: UUID,
        source: ImportSource,
    ) -> UUID:
        """Cria o título, o cliente (se necessário) e o registro de criação no histórico."""
        company = self._company(title.key.company_code)
        customer = self._customer(company, title)
        receivable = Receivable(
            company_id=company.id,
            customer_id=customer.id,
            erp_external_id=title.key.external_id,
        )
        self._apply(receivable, title, status, run_id, source)
        self.session.add(receivable)
        self.session.flush()
        self._log(receivable, title, run_id, source, change=None)
        self.session.flush()
        return receivable.id

    def update(
        self,
        title: FinancialTitle,
        *,
        status: ReceivableStatus,
        change: FinancialChange | None,
        run_id: UUID,
        source: ImportSource,
    ) -> None:
        """Atualiza o título; alterações financeiras geram registro no histórico."""
        receivable = self._find(title.key)
        if receivable is None:
            raise EntityNotFoundError("Receivable", title.key.external_id)  # type: ignore[arg-type]
        self._apply(receivable, title, status, run_id, source)
        if change is not None:
            self._log(receivable, title, run_id, source, change)
        self.session.flush()


class SqlAlchemyImportRunStore:
    """Execuções em ``processing_runs`` + detalhe em ``erp_import_batches``."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self._sequences: dict[UUID, int] = {}

    def start(self, source: ImportSource, actor: Actor, reprocess_of: UUID | None) -> UUID:
        """Cria a execução (status ``running``)."""
        run = ProcessingRun(
            run_type=ProcessingType.ERP_IMPORT,
            status=ProcessingStatus.RUNNING,
            started_at=utcnow(),
            triggered_by_user_id=actor.user_id,
        )
        self.session.add(run)
        self.session.flush()
        batch = ErpImportBatch(
            processing_run_id=run.id,
            reprocess_of_id=reprocess_of,
            source_type=source.source_type,
            source_name=source.name[:255],
            scope=source.scope,
            file_sha256=source.sha256,
            file_size_bytes=source.size_bytes,
        )
        self.session.add(batch)
        self.session.flush()
        return batch.id

    def _batch(self, run_id: UUID) -> ErpImportBatch:
        batch = self.session.get(ErpImportBatch, run_id)
        if batch is None:
            raise EntityNotFoundError("ErpImportBatch", run_id)
        return batch

    def find_successful_by_hash(self, sha256: str) -> UUID | None:
        """Última importação concluída (total ou parcial) do mesmo arquivo."""
        stmt = (
            select(ErpImportBatch.id)
            .where(
                ErpImportBatch.file_sha256 == sha256,
                ErpImportBatch.outcome.in_([ImportOutcome.SUCCEEDED, ImportOutcome.PARTIAL]),
            )
            .order_by(ErpImportBatch.created_at.desc())
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def add_issues(self, run_id: UUID, issues: Sequence[RecordIssue]) -> None:
        """Grava inconsistências com sequência crescente por execução."""
        if not issues:
            return
        if run_id not in self._sequences:
            current = self.session.scalar(
                select(func.max(ErpImportIssue.sequence)).where(ErpImportIssue.batch_id == run_id)
            )
            self._sequences[run_id] = current or 0
        for issue in issues:
            self._sequences[run_id] += 1
            self.session.add(
                ErpImportIssue(
                    batch_id=run_id,
                    sequence=self._sequences[run_id],
                    line_number=issue.location.line_number,
                    reference=(issue.location.reference or None) and issue.location.reference[:255],
                    title_key=issue.title_key,
                    field_name=issue.field_name,
                    code=issue.code,
                    severity=issue.severity,
                    message=issue.message,
                )
            )
        self.session.flush()

    def finish(
        self,
        run_id: UUID,
        *,
        outcome: ImportOutcome,
        counters: ImportCounters,
        checkpoint: str | None,
        error_message: str | None,
    ) -> None:
        """Encerra a execução e registra a auditoria."""
        batch = self._batch(run_id)
        run = batch.processing_run
        run.status = (
            ProcessingStatus.FAILED
            if outcome is ImportOutcome.FAILED
            else ProcessingStatus.SUCCEEDED
        )
        run.finished_at = max(utcnow(), run.started_at or utcnow())
        run.records_processed = counters.received
        run.records_failed = counters.invalid + counters.duplicated
        run.error_message = error_message
        batch.outcome = outcome
        batch.checkpoint_after = checkpoint
        for name, value in counters.as_dict().items():
            setattr(batch, name, value)
        self.session.add(
            AuditLog(
                user_id=run.triggered_by_user_id,
                action=AuditAction.CREATE,
                entity_type="erp_import_batch",
                entity_id=str(batch.id),
                changes={
                    "source_type": batch.source_type.value,
                    "source_name": batch.source_name,
                    "outcome": outcome.value,
                    "reprocess_of": str(batch.reprocess_of_id) if batch.reprocess_of_id else None,
                    "counters": counters.as_dict(),
                },
            )
        )
        self.session.flush()

    def get_info(self, run_id: UUID) -> ImportRunInfo:
        """Dados da execução para relatório."""
        batch = self._batch(run_id)
        run = batch.processing_run
        counters = ImportCounters(**{n: getattr(batch, n) for n in ImportCounters().as_dict()})
        return ImportRunInfo(
            run_id=batch.id,
            source=ImportSource(
                source_type=batch.source_type,
                name=batch.source_name,
                scope=batch.scope,
                sha256=batch.file_sha256,
                size_bytes=batch.file_size_bytes,
            ),
            outcome=batch.outcome,
            counters=counters,
            started_at=run.started_at or batch.created_at,
            finished_at=run.finished_at,
            reprocess_of=batch.reprocess_of_id,
            error_message=run.error_message,
        )

    def list_issues(self, run_id: UUID) -> Sequence[RecordIssue]:
        """Inconsistências da execução, na ordem de registro."""
        rows = self.session.scalars(
            select(ErpImportIssue)
            .where(ErpImportIssue.batch_id == run_id)
            .order_by(ErpImportIssue.sequence)
        ).all()
        return [
            RecordIssue(
                code=row.code,
                message=row.message,
                field_name=row.field_name,
                severity=row.severity,
                location=RecordLocation(line_number=row.line_number, reference=row.reference),
                title_key=row.title_key,
            )
            for row in rows
        ]


class SqlAlchemyImportLockStore:
    """Bloqueio por linha única em ``import_locks`` (funciona entre processos)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def acquire(self, name: str, owner: str, ttl_seconds: int) -> bool:
        """Remove bloqueio expirado e tenta inserir o novo (unicidade garante exclusão)."""
        now = utcnow()
        self.session.execute(
            delete(ImportLock).where(ImportLock.name == name, ImportLock.expires_at < now)
        )
        self.session.add(
            ImportLock(name=name, owner=owner, expires_at=now + timedelta(seconds=ttl_seconds))
        )
        try:
            self.session.flush()
        except IntegrityError:
            self.session.rollback()
            return False
        return True

    def release(self, name: str, owner: str) -> None:
        """Libera apenas o bloqueio do próprio dono."""
        self.session.execute(
            delete(ImportLock).where(ImportLock.name == name, ImportLock.owner == owner)
        )


class SqlAlchemyCheckpointStore:
    """Checkpoints em ``sync_checkpoints``."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, scope: str) -> str | None:
        """Último checkpoint gravado para o escopo."""
        return self.session.scalars(
            select(SyncCheckpoint.value).where(SyncCheckpoint.scope == scope)
        ).first()

    def save(self, scope: str, value: str, run_id: UUID) -> None:
        """Cria ou atualiza o checkpoint."""
        checkpoint = self.session.scalars(
            select(SyncCheckpoint).where(SyncCheckpoint.scope == scope)
        ).one_or_none()
        if checkpoint is None:
            self.session.add(SyncCheckpoint(scope=scope, value=value, batch_id=run_id))
        else:
            checkpoint.value = value
            checkpoint.batch_id = run_id
        self.session.flush()
