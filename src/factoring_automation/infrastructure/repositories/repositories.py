"""Repositórios concretos por entidade."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from factoring_automation.domain.enums import BorderoStatus, ReceivableStatus
from factoring_automation.domain.exceptions import ReceivableAlreadyInBorderoError
from factoring_automation.domain.policies import (
    ensure_bordero_is_editable,
    ensure_receivable_is_eligible,
)
from factoring_automation.domain.value_objects import normalize_cnpj
from factoring_automation.infrastructure.persistence.models import (
    Approval,
    AuditLog,
    Bordero,
    BorderoItem,
    Company,
    Customer,
    Document,
    FactoringCompany,
    Invoice,
    ProcessingRun,
    Receivable,
    User,
    ValidationHistory,
)
from factoring_automation.infrastructure.repositories.base import (
    AppendOnlySqlAlchemyRepository,
    SqlAlchemyRepository,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date
    from decimal import Decimal
    from uuid import UUID

    from factoring_automation.domain.enums import ProcessingType


class CompanyRepository(SqlAlchemyRepository[Company]):
    """Empresas (cedentes)."""

    model = Company

    def get_by_cnpj(self, cnpj: str) -> Company | None:
        """Busca por CNPJ (com ou sem máscara)."""
        stmt = select(Company).where(Company.cnpj == normalize_cnpj(cnpj))
        return self.session.scalars(stmt).one_or_none()


class CustomerRepository(SqlAlchemyRepository[Customer]):
    """Clientes (sacados)."""

    model = Customer

    def get_by_cnpj(self, company_id: UUID, cnpj: str) -> Customer | None:
        """Busca o cliente de uma empresa pelo CNPJ."""
        stmt = select(Customer).where(
            Customer.company_id == company_id, Customer.cnpj == normalize_cnpj(cnpj)
        )
        return self.session.scalars(stmt).one_or_none()

    def get_by_erp_id(self, company_id: UUID, erp_customer_id: str) -> Customer | None:
        """Busca pelo código do cliente no ERP."""
        stmt = select(Customer).where(
            Customer.company_id == company_id, Customer.erp_customer_id == erp_customer_id
        )
        return self.session.scalars(stmt).one_or_none()


class FactoringCompanyRepository(SqlAlchemyRepository[FactoringCompany]):
    """Empresas de factoring."""

    model = FactoringCompany

    def get_by_cnpj(self, cnpj: str) -> FactoringCompany | None:
        """Busca por CNPJ."""
        stmt = select(FactoringCompany).where(FactoringCompany.cnpj == normalize_cnpj(cnpj))
        return self.session.scalars(stmt).one_or_none()


class InvoiceRepository(SqlAlchemyRepository[Invoice]):
    """Notas fiscais."""

    model = Invoice

    def get_by_number(self, company_id: UUID, number: str, series: str = "1") -> Invoice | None:
        """Busca pela numeração da nota."""
        stmt = select(Invoice).where(
            Invoice.company_id == company_id, Invoice.number == number, Invoice.series == series
        )
        return self.session.scalars(stmt).one_or_none()


class ReceivableRepository(SqlAlchemyRepository[Receivable]):
    """Recebíveis."""

    model = Receivable

    def get_by_erp_id(self, company_id: UUID, erp_external_id: str) -> Receivable | None:
        """Busca pelo identificador externo do ERP."""
        stmt = select(Receivable).where(
            Receivable.company_id == company_id,
            Receivable.erp_external_id == erp_external_id,
        )
        return self.session.scalars(stmt).one_or_none()

    def list_by_status(
        self, status: ReceivableStatus, *, company_id: UUID | None = None
    ) -> Sequence[Receivable]:
        """Lista por status, ordenado por vencimento."""
        stmt = select(Receivable).where(Receivable.status == status)
        if company_id is not None:
            stmt = stmt.where(Receivable.company_id == company_id)
        return self.session.scalars(stmt.order_by(Receivable.due_date, Receivable.id)).all()

    def list_due_between(
        self, start: date, end: date, *, company_id: UUID | None = None
    ) -> Sequence[Receivable]:
        """Lista recebíveis com vencimento no intervalo fechado ``[start, end]``."""
        stmt = select(Receivable).where(Receivable.due_date.between(start, end))
        if company_id is not None:
            stmt = stmt.where(Receivable.company_id == company_id)
        return self.session.scalars(stmt.order_by(Receivable.due_date, Receivable.id)).all()


class DocumentRepository(SqlAlchemyRepository[Document]):
    """Documentos."""

    model = Document

    def list_for_receivable(self, receivable_id: UUID) -> Sequence[Document]:
        """Documentos vinculados a um recebível."""
        stmt = select(Document).where(Document.receivable_id == receivable_id)
        return self.session.scalars(stmt.order_by(Document.created_at)).all()


class BorderoRepository(SqlAlchemyRepository[Bordero]):
    """Borderôs e seus itens."""

    model = Bordero

    def get_by_number(self, factoring_company_id: UUID, number: str) -> Bordero | None:
        """Busca pela numeração na empresa de factoring."""
        stmt = select(Bordero).where(
            Bordero.factoring_company_id == factoring_company_id, Bordero.number == number
        )
        return self.session.scalars(stmt).one_or_none()

    def find_active_item(self, receivable_id: UUID) -> BorderoItem | None:
        """Item ativo do recebível em qualquer borderô, se houver."""
        stmt = select(BorderoItem).where(
            BorderoItem.receivable_id == receivable_id, BorderoItem.is_active.is_(True)
        )
        return self.session.scalars(stmt).one_or_none()

    def add_receivable(
        self, bordero: Bordero, receivable: Receivable, amount: Decimal | None = None
    ) -> BorderoItem:
        """Inclui um recebível no borderô (valor padrão: saldo em aberto).

        Raises:
            ReceivableAlreadyInBorderoError: já está neste ou em outro borderô ativo.
            IncompatibleReceivableError / BorderoNotEditableError: regras de domínio.
        """
        active = self.find_active_item(receivable.id)
        if active is not None:
            raise ReceivableAlreadyInBorderoError(receivable.id, active.bordero_id)
        ensure_receivable_is_eligible(bordero, receivable)

        item = BorderoItem(
            receivable=receivable,
            amount=amount if amount is not None else receivable.open_balance,
        )
        bordero.items.append(item)
        receivable.status = ReceivableStatus.IN_BORDERO
        self.flush()
        return item

    def remove_receivable(self, bordero: Bordero, receivable: Receivable) -> None:
        """Retira um recebível de um borderô em rascunho, devolvendo-o a ``OPEN``."""
        ensure_bordero_is_editable(bordero)
        for item in list(bordero.items):
            if item.receivable_id == receivable.id:
                bordero.items.remove(item)
                receivable.status = ReceivableStatus.OPEN
        self.flush()

    def cancel(self, bordero: Bordero) -> None:
        """Cancela o borderô, desativando os itens e liberando os recebíveis."""
        bordero.status = BorderoStatus.CANCELLED
        for item in bordero.items:
            if item.is_active:
                item.is_active = False
                if item.receivable.status is ReceivableStatus.IN_BORDERO:
                    item.receivable.status = ReceivableStatus.OPEN
        self.flush()


class ApprovalRepository(SqlAlchemyRepository[Approval]):
    """Aprovações de borderô."""

    model = Approval

    def list_for_bordero(self, bordero_id: UUID) -> Sequence[Approval]:
        """Aprovações de um borderô."""
        stmt = select(Approval).where(Approval.bordero_id == bordero_id)
        return self.session.scalars(stmt.order_by(Approval.created_at)).all()


class UserRepository(SqlAlchemyRepository[User]):
    """Usuários."""

    model = User

    def get_by_username(self, username: str) -> User | None:
        """Busca pelo login."""
        return self.session.scalars(select(User).where(User.username == username)).one_or_none()


class ProcessingRunRepository(SqlAlchemyRepository[ProcessingRun]):
    """Execuções de processamento."""

    model = ProcessingRun

    def list_recent(
        self, *, run_type: ProcessingType | None = None, limit: int = 20
    ) -> Sequence[ProcessingRun]:
        """Execuções mais recentes primeiro."""
        stmt = select(ProcessingRun)
        if run_type is not None:
            stmt = stmt.where(ProcessingRun.run_type == run_type)
        stmt = stmt.order_by(ProcessingRun.created_at.desc()).limit(limit)
        return self.session.scalars(stmt).all()


class ValidationHistoryRepository(AppendOnlySqlAlchemyRepository[ValidationHistory]):
    """Histórico de validações (somente inclusão)."""

    model = ValidationHistory

    def list_for_receivable(self, receivable_id: UUID) -> Sequence[ValidationHistory]:
        """Histórico de um recebível, do mais antigo ao mais recente."""
        stmt = select(ValidationHistory).where(ValidationHistory.receivable_id == receivable_id)
        return self.session.scalars(stmt.order_by(ValidationHistory.created_at)).all()


class AuditLogRepository(AppendOnlySqlAlchemyRepository[AuditLog]):
    """Log de auditoria (somente inclusão)."""

    model = AuditLog

    def list_for_entity(self, entity_type: str, entity_id: str) -> Sequence[AuditLog]:
        """Trilha de auditoria de uma entidade."""
        stmt = select(AuditLog).where(
            AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id
        )
        return self.session.scalars(stmt.order_by(AuditLog.created_at)).all()
