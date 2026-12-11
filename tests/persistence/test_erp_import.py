"""Serviço de importação/sincronização com persistência real (SQLite ou PostgreSQL)."""

from __future__ import annotations

import threading
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select

from factoring_automation.application.use_cases.import_receivables import (
    ImportOptions,
    ImportReceivablesService,
)
from factoring_automation.domain.enums import ProcessingStatus, ReceivableStatus, UserRole
from factoring_automation.domain.exceptions import (
    AlreadyImportedError,
    ImportInProgressError,
    PermissionDeniedError,
)
from factoring_automation.domain.finance import ParsedRecord, RecordLocation, TitleKey
from factoring_automation.domain.finance.import_run import (
    Actor,
    ImportOutcome,
    ImportSource,
    SourceType,
)
from factoring_automation.infrastructure.persistence import IntegrityViolationError
from factoring_automation.infrastructure.persistence.guards import HistoryProtectionError
from factoring_automation.infrastructure.persistence.models import (
    AuditLog,
    Company,
    ErpImportBatch,
    ErpImportIssue,
    FinancialChangeLog,
    ImportLock,
    Receivable,
    SyncCheckpoint,
)
from factoring_automation.infrastructure.persistence.types import utcnow
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from factoring_automation.integrations.erp.file import FileErpConnector
from factoring_automation.integrations.erp.record import build_record
from factoring_automation.integrations.erp.senior.config import SeniorSoapConfig
from factoring_automation.integrations.erp.senior.connector import SeniorSoapConnector
from factoring_automation.integrations.erp.senior.simulator import SeniorG5Simulator
from factoring_automation.integrations.erp.senior.soap_client import SeniorSoapClient
from factoring_automation.presentation.reports.import_report import (
    issues_to_csv,
    report_to_dict,
    report_to_text,
)
from tests.erp_samples import CNPJ_B, row, write_csv

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    import httpx

    from factoring_automation.application.dto.import_report import ImportReport
    from factoring_automation.infrastructure.persistence import Database

OPERATOR = Actor(role=UserRole.OPERATOR)
MAX = 5 * 1024 * 1024


@pytest.fixture(autouse=True)
def erp_company(database: Database) -> None:
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        uow.companies.add(
            Company(legal_name="Empresa Demo", cnpj="11222333000181", erp_company_code="1")
        )
        uow.commit()


@pytest.fixture
def service(database: Database) -> ImportReceivablesService:
    return ImportReceivablesService(
        lambda: SqlAlchemyUnitOfWork(database.session_factory), ImportOptions(chunk_size=2)
    )


@pytest.fixture
def import_file(database: Database, tmp_path: Path) -> Callable[..., ImportReport]:
    counter = iter(range(1000))

    def run(
        rows: list[dict[str, str]],
        *,
        reprocess: bool = False,
        name: str | None = None,
        actor: Actor = OPERATOR,
    ) -> ImportReport:
        path = write_csv(tmp_path / (name or f"f{next(counter)}.csv"), rows)
        svc = ImportReceivablesService(
            lambda: SqlAlchemyUnitOfWork(database.session_factory),
            ImportOptions(chunk_size=2, reprocess=reprocess),
        )
        return svc.run(FileErpConnector(path, max_bytes=MAX), actor)

    return run


def _receivable(database: Database, number: str) -> Receivable:
    with database.session_scope() as session:
        stmt = select(Receivable).where(Receivable.title_number == number)
        receivable = session.scalars(stmt).one()
        session.expunge(receivable)
        return receivable


def _changes(database: Database, number: str) -> list[FinancialChangeLog]:
    with database.session_scope() as session:
        rows = session.scalars(
            select(FinancialChangeLog)
            .where(FinancialChangeLog.erp_title_key == f"1|1|DP|{number}")
            .order_by(FinancialChangeLog.created_at)
        ).all()
        session.expunge_all()
        return list(rows)


# --- importação válida / inválida ----------------------------------------------
def test_valid_import_creates_titles_customers_and_history(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    report = import_file(
        [
            row("1"),
            row("2", cnpj_cliente=CNPJ_B, codigo_cliente="200", razao_social="Cliente B"),
            row("3"),
        ]
    )

    assert report.outcome is ImportOutcome.SUCCEEDED
    assert report.counters.as_dict() | {} == {
        "received": 3,
        "valid": 3,
        "invalid": 0,
        "new": 3,
        "updated": 0,
        "unchanged": 0,
        "duplicated": 0,
        "errors": 0,
        "warnings": 0,
        "blank_lines": 0,
    }
    assert report.duration_seconds is not None
    assert report.duration_seconds >= 0
    receivable = _receivable(database, "1")
    assert receivable.erp_external_id == "1|1|DP|1"
    assert (receivable.erp_company_code, receivable.erp_branch_code, receivable.erp_title_type) == (
        "1",
        "1",
        "DP",
    )
    assert receivable.original_amount == Decimal("1500.00")
    assert receivable.erp_status == "AB"
    assert receivable.status is ReceivableStatus.OPEN
    assert receivable.source_identifiers == {
        "codEmp": "1",
        "codFil": "1",
        "codTpt": "DP",
        "numTit": "1",
        "codCli": "100",
        "sitTit": "AB",
        "filNfv": "1",
        "codSnf": "1",
        "numNfv": "9001",
    }
    assert receivable.erp_source == "csv"
    assert receivable.last_import_batch_id == report.run_id
    (creation,) = _changes(database, "1")
    assert creation.previous_open_balance is None
    assert creation.new_open_balance == Decimal("1500.00")
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.customers.count() == 2
        assert uow.audit_logs.count() == 1


def test_partial_import_keeps_valid_rows_and_reports_errors_by_line(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    report = import_file(
        [
            row("1"),
            row("2", cnpj_cliente="12345678000100"),
            {},
            row("3", data_emissao="31/02/2026", valor_original="1.234"),
            row("4"),
        ]
    )

    counters = report.counters
    assert report.outcome is ImportOutcome.PARTIAL
    assert (counters.received, counters.valid, counters.invalid, counters.new) == (4, 2, 2, 2)
    assert counters.blank_lines == 1
    assert counters.errors == 3
    by_line = report.issues_by_line()
    assert {i.code for i in by_line[3]} == {"invalid_cnpj"}
    assert {i.field_name for i in by_line[5]} == {"data_emissao", "valor_original"}
    assert set(report.issues_by_title()) == {"1|1|DP|2", "1|1|DP|3"}
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.receivables.count() == 2


def test_unknown_company_and_missing_name_are_row_errors(
    import_file: Callable[..., ImportReport],
) -> None:
    report = import_file(
        [
            row("1", codigo_empresa="99"),
            row("2", cnpj_cliente=CNPJ_B, codigo_cliente="555", razao_social=""),
            row("3"),
        ]
    )
    assert report.counters.new == 1
    assert report.counters.invalid == 2
    assert {i.code for i in report.issues} == {"missing_reference_data"}


# --- duplicidades, idempotência e reprocessamento --------------------------------
def test_duplicates_in_same_file(import_file: Callable[..., ImportReport]) -> None:
    report = import_file([row("1"), row("1"), row("1", saldo_aberto="10,00")])
    assert report.counters.new == 1
    assert report.counters.duplicated == 2
    messages = [i.message for i in report.issues if i.code == "duplicate_in_source"]
    assert "idêntico" in messages[0]
    assert "divergentes" in messages[1]


def test_same_file_is_not_imported_twice_but_can_be_reprocessed(
    database: Database, tmp_path: Path, service: ImportReceivablesService
) -> None:
    path = write_csv(tmp_path / "t.csv", [row("1"), row("2")])
    first = service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR)

    with pytest.raises(AlreadyImportedError):
        service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR)

    reprocess = ImportReceivablesService(
        lambda: SqlAlchemyUnitOfWork(database.session_factory), ImportOptions(reprocess=True)
    ).run(FileErpConnector(path, max_bytes=MAX), OPERATOR)
    assert reprocess.reprocess_of == first.run_id
    assert reprocess.counters.unchanged == 2
    assert reprocess.counters.new == 0
    assert len(_changes(database, "1")) == 1  # reprocessar não gera alteração falsa


def test_titles_are_matched_by_key_not_by_cnpj_invoice_or_amount(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    import_file([row("1")])
    report = import_file([row("2")])  # mesmo CNPJ, NF e valor; outro número de título
    assert report.counters.new == 1
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.receivables.count() == 2


# --- alterações financeiras --------------------------------------------------------
def test_balance_and_status_changes_are_traceable(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    first = import_file([row("1"), row("2")])
    second = import_file(
        [
            row("1", saldo_aberto="500,00"),
            row("2", situacao="LQ", situacao_anterior="AB", saldo_aberto="0,00"),
        ]
    )

    assert second.counters.updated == 2
    balance = _changes(database, "1")[-1]
    assert (balance.previous_open_balance, balance.new_open_balance) == (
        Decimal("1500.00"),
        Decimal("500.00"),
    )
    assert balance.batch_id == second.run_id
    assert balance.source_type is SourceType.CSV
    paid = _changes(database, "2")[-1]
    assert (paid.previous_erp_status, paid.new_erp_status) == ("AB", "LQ")
    assert (paid.previous_status, paid.new_status) == (ReceivableStatus.OPEN, ReceivableStatus.PAID)
    assert _receivable(database, "2").status is ReceivableStatus.PAID
    assert first.run_id != second.run_id


def test_non_financial_change_updates_without_financial_log(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    import_file([row("1")])
    report = import_file([row("1", data_vencimento="20/02/2026")])
    assert report.counters.updated == 1
    assert len(_changes(database, "1")) == 1


def test_local_bordero_status_is_kept_while_erp_title_is_open(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    import_file([row("1")])
    with database.session_scope() as session:
        receivable = session.scalars(select(Receivable)).one()
        receivable.status = ReceivableStatus.IN_BORDERO

    import_file([row("1", saldo_aberto="1.000,00")])
    assert _receivable(database, "1").status is ReceivableStatus.IN_BORDERO

    import_file([row("1", situacao="LQ", saldo_aberto="0,00")])
    assert _receivable(database, "1").status is ReceivableStatus.PAID


# --- Senior (simulador) -------------------------------------------------------------
def _senior_connector(sim: SeniorG5Simulator, **config: object) -> SeniorSoapConnector:
    cfg = SeniorSoapConfig(
        base_url="https://erp.invalid",
        user=sim.user,
        password=sim.password,
        system_id="FACTORING",
        **{"page_size": 2, **config},  # type: ignore[arg-type]
    )
    client = SeniorSoapClient(cfg, transport=sim.transport(), sleep=lambda _s: None)
    return SeniorSoapConnector(
        client,
        company_code=1,
        branch_code=1,
        customer_names=sim.name_resolver(),
        source_type=SourceType.SIMULATOR,
    )


def test_senior_sync_incremental_with_checkpoint_and_confirmation(
    database: Database, service: ImportReceivablesService
) -> None:
    sim = SeniorG5Simulator.with_sample_data(titles=5)
    first = service.run(_senior_connector(sim, confirm_batches=True), OPERATOR)
    assert first.counters.new == 5
    assert first.outcome is ImportOutcome.SUCCEEDED
    assert {t.export_state for t in sim.titles} == {"S"}

    sim.change("SIM00003", vlrAbe=Decimal("100.00"))
    second = service.run(_senior_connector(sim, confirm_batches=True), OPERATOR)
    assert (second.counters.received, second.counters.updated) == (1, 1)
    with database.session_scope() as session:
        checkpoint = session.scalars(select(SyncCheckpoint)).one()
        assert checkpoint.scope == "senior:emp=1:fil=1"
        assert checkpoint.batch_id == second.run_id
    change = _changes(database, "SIM00003")[-1]
    assert change.new_open_balance == Decimal("100.00")
    assert change.source_type is SourceType.SIMULATOR


def test_communication_failure_marks_run_failed_without_checkpoint_or_confirmation(
    database: Database, service: ImportReceivablesService
) -> None:
    sim = SeniorG5Simulator.with_sample_data(titles=5)
    original_handle = sim.handle
    calls = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] >= 2:  # o primeiro lote chega; os seguintes falham
            sim.fail_next("timeout")
        return original_handle(request)

    sim.handle = flaky  # type: ignore[method-assign]
    connector = _senior_connector(sim, confirm_batches=True, max_retries=1)
    report = service.run(connector, OPERATOR)

    assert report.outcome is ImportOutcome.FAILED
    assert "indisponível" in (report.error_message or "")
    assert report.counters.new == 2  # registros do primeiro lote ficam gravados e rastreados
    assert "Confirmar" not in sim.calls
    with database.session_scope() as session:
        assert session.scalars(select(SyncCheckpoint)).first() is None
        batch = session.get(ErpImportBatch, report.run_id)
        assert batch is not None
        assert batch.processing_run.status is ProcessingStatus.FAILED


# --- concorrência e permissões ------------------------------------------------------
class _BlockingConnector:
    """Conector que pausa a leitura até ser liberado (simula importação longa)."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    @property
    def source(self) -> ImportSource:
        return ImportSource(SourceType.SIMULATOR, "bloqueante", scope="file")

    def iter_records(self, checkpoint: str | None = None) -> Iterator[ParsedRecord]:
        self.started.set()
        self.release.wait(timeout=10)
        yield build_record(row("1"), RecordLocation(line_number=2))

    def next_checkpoint(self) -> str | None:
        return None

    def acknowledge(self) -> None:
        return None


def test_concurrent_imports_on_same_scope_are_blocked(
    service: ImportReceivablesService, tmp_path: Path
) -> None:
    blocking = _BlockingConnector()
    results: list[object] = []
    worker = threading.Thread(target=lambda: results.append(service.run(blocking, OPERATOR)))
    worker.start()
    assert blocking.started.wait(timeout=10)
    try:
        path = write_csv(tmp_path / "x.csv", [row("2")])
        with pytest.raises(ImportInProgressError):
            service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR)
    finally:
        blocking.release.set()
        worker.join(timeout=10)
    assert len(results) == 1
    path = write_csv(tmp_path / "y.csv", [row("3")])
    assert service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR).counters.new == 1


def test_expired_lock_is_taken_over(
    database: Database, service: ImportReceivablesService, tmp_path: Path
) -> None:
    with database.session_scope() as session:
        session.add(
            ImportLock(
                name="erp-import:file", owner="morto", expires_at=utcnow() - timedelta(minutes=1)
            )
        )
    path = write_csv(tmp_path / "t.csv", [row("1")])
    assert service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR).counters.new == 1
    with database.session_scope() as session:
        assert session.scalars(select(ImportLock)).first() is None


def test_active_lock_blocks(
    database: Database, service: ImportReceivablesService, tmp_path: Path
) -> None:
    with database.session_scope() as session:
        session.add(
            ImportLock(
                name="erp-import:file", owner="outro", expires_at=utcnow() + timedelta(minutes=5)
            )
        )
    path = write_csv(tmp_path / "t.csv", [row("1")])
    with pytest.raises(ImportInProgressError):
        service.run(FileErpConnector(path, max_bytes=MAX), OPERATOR)


@pytest.mark.parametrize("role", [UserRole.VIEWER, UserRole.APPROVER])
def test_only_operators_and_admins_can_import(
    import_file: Callable[..., ImportReport], role: UserRole
) -> None:
    with pytest.raises(PermissionDeniedError):
        import_file([row("1")], actor=Actor(role=role))


# --- histórico e relatórios -----------------------------------------------------------
def test_history_cannot_be_changed_or_deleted(
    database: Database, import_file: Callable[..., ImportReport]
) -> None:
    report = import_file([row("1"), row("2", cnpj_cliente="1")])
    session = database.session()
    try:
        for model in (FinancialChangeLog, ErpImportIssue, AuditLog):
            entry = session.scalars(select(model)).first()
            assert entry is not None
            with pytest.raises(HistoryProtectionError):
                session.delete(entry)
                session.flush()
            session.rollback()
        change = session.scalars(select(FinancialChangeLog)).one()
        change.new_open_balance = Decimal("1.00")
        with pytest.raises(HistoryProtectionError):
            session.flush()
        session.rollback()
        batch = session.get(ErpImportBatch, report.run_id)
        with pytest.raises(HistoryProtectionError):
            session.delete(batch)
            session.flush()
        session.rollback()
    finally:
        session.close()

    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        receivable = uow.receivables.get_by_erp_id(
            uow.companies.list()[0].id, TitleKey("1", "1", "DP", "1").external_id
        )
        assert receivable is not None
        with pytest.raises(IntegrityViolationError):
            uow.receivables.delete(receivable)


def test_report_can_be_reloaded_and_rendered(
    service: ImportReceivablesService, import_file: Callable[..., ImportReport]
) -> None:
    report = import_file([row("1"), row("2", data_vencimento="x")])
    reloaded = service.load_report(report.run_id)

    assert reloaded.counters == report.counters
    assert reloaded.issues == report.issues
    data = report_to_dict(reloaded)
    assert data["contadores"]["invalid"] == 1
    assert data["origem"]["sha256"] == report.source.sha256
    text = report_to_text(reloaded)
    assert "Registros recebidos" in text
    assert "linha 3" in text
    csv_text = issues_to_csv(reloaded)
    assert csv_text.splitlines()[0] == "linha;referencia;titulo;campo;gravidade;codigo;mensagem"
    assert "data_vencimento" in csv_text


def test_failed_chunk_falls_back_to_record_by_record(
    import_file: Callable[..., ImportReport], monkeypatch: pytest.MonkeyPatch
) -> None:
    from factoring_automation.infrastructure.repositories.financial_import import (  # noqa: PLC0415
        SqlAlchemyTitleStore,
    )

    original = SqlAlchemyTitleStore.insert

    def failing_insert(self: SqlAlchemyTitleStore, title: object, **kwargs: object) -> object:
        if getattr(title, "key").title_number == "2":  # noqa: B009
            msg = "falha simulada de gravação"
            raise RuntimeError(msg)
        return original(self, title, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(SqlAlchemyTitleStore, "insert", failing_insert)
    report = import_file([row("1"), row("2"), row("3")])

    assert report.outcome is ImportOutcome.PARTIAL
    assert (report.counters.new, report.counters.invalid) == (2, 1)
    (issue,) = report.issues
    assert issue.code == "persistence_error"
    assert issue.location.line_number == 3
