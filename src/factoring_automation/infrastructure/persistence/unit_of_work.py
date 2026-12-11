"""Unit of Work sobre SQLAlchemy: uma sessão, vários repositórios, uma transação."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from factoring_automation.infrastructure.repositories import (
    ApprovalRepository,
    AuditLogRepository,
    BorderoRepository,
    CompanyRepository,
    CustomerRepository,
    DocumentRepository,
    FactoringCompanyRepository,
    InvoiceRepository,
    ProcessingRunRepository,
    ReceivableRepository,
    UserRepository,
    ValidationHistoryRepository,
)
from factoring_automation.infrastructure.repositories.financial_import import (
    SqlAlchemyCheckpointStore,
    SqlAlchemyImportLockStore,
    SqlAlchemyImportRunStore,
    SqlAlchemyTitleStore,
)

if TYPE_CHECKING:
    from types import TracebackType

    from sqlalchemy.orm import Session, sessionmaker


class SqlAlchemyUnitOfWork:
    """Uso::

        with SqlAlchemyUnitOfWork(database.session_factory) as uow:
            uow.companies.add(company)
            uow.commit()

    Sem ``commit`` explícito, as alterações são desfeitas ao sair do bloco.
    Também atende à porta ``FinancialImportUnitOfWork`` (Etapa 03).
    """

    titles: SqlAlchemyTitleStore
    import_runs: SqlAlchemyImportRunStore
    import_locks: SqlAlchemyImportLockStore
    checkpoints: SqlAlchemyCheckpointStore

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    @property
    def session(self) -> Session:
        """Sessão ativa (somente dentro do bloco ``with``)."""
        if self._session is None:
            raise RuntimeError("Unit of Work não iniciada: use 'with'.")
        return self._session

    def __enter__(self) -> Self:
        session = self._session_factory()
        self._session = session
        self.companies = CompanyRepository(session)
        self.customers = CustomerRepository(session)
        self.factoring_companies = FactoringCompanyRepository(session)
        self.invoices = InvoiceRepository(session)
        self.receivables = ReceivableRepository(session)
        self.documents = DocumentRepository(session)
        self.borderos = BorderoRepository(session)
        self.approvals = ApprovalRepository(session)
        self.users = UserRepository(session)
        self.processing_runs = ProcessingRunRepository(session)
        self.validation_history = ValidationHistoryRepository(session)
        self.audit_logs = AuditLogRepository(session)
        self.titles = SqlAlchemyTitleStore(session)
        self.import_runs = SqlAlchemyImportRunStore(session)
        self.import_locks = SqlAlchemyImportLockStore(session)
        self.checkpoints = SqlAlchemyCheckpointStore(session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            self.rollback()  # no-op se já houve commit
        finally:
            self.session.close()
            self._session = None

    def commit(self) -> None:
        """Confirma a transação."""
        self.session.commit()

    def rollback(self) -> None:
        """Desfaz alterações não confirmadas."""
        self.session.rollback()
