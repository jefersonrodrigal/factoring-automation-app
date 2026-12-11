"""CRUD genérico, validações de modelo e restrições de integridade."""

from __future__ import annotations

import uuid
from datetime import UTC, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from factoring_automation.domain.enums import (
    ApprovalDecision,
    AuditAction,
    DocumentType,
    ProcessingStatus,
    ProcessingType,
    ReceivableStatus,
    ValidationResult,
)
from factoring_automation.domain.exceptions import InvalidCnpjError
from factoring_automation.infrastructure.persistence import (
    EntityNotFoundError,
    IntegrityViolationError,
)
from factoring_automation.infrastructure.persistence.models import (
    Approval,
    AuditLog,
    Company,
    Document,
    ProcessingRun,
    ValidationHistory,
)
from tests.factories import TODAY

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.unit_of_work import (
        SqlAlchemyUnitOfWork,
    )
    from tests.factories import Factory


def test_company_crud(uow: SqlAlchemyUnitOfWork) -> None:
    company = uow.companies.add(Company(legal_name="ACME Ltda.", cnpj="11.222.333/0001-81"))
    assert isinstance(company.id, uuid.UUID)
    assert company.cnpj == "11222333000181"
    assert company.is_active is True

    assert uow.companies.get(company.id) is company
    assert uow.companies.get_by_cnpj("11222333000181") is company
    assert uow.companies.count() == 1
    assert list(uow.companies.list()) == [company]

    uow.companies.update(company, trade_name="ACME")
    assert uow.companies.get_or_raise(company.id).trade_name == "ACME"

    uow.companies.delete(company)
    assert uow.companies.get(company.id) is None
    with pytest.raises(EntityNotFoundError):
        uow.companies.get_or_raise(company.id)


def test_update_rejects_unknown_fields(factory: Factory) -> None:
    company = factory.company()
    with pytest.raises(AttributeError, match="inexistentes"):
        factory.uow.companies.update(company, nao_existe=1)


def test_crud_is_persisted_after_commit(uow: SqlAlchemyUnitOfWork, factory: Factory) -> None:
    company = factory.company()
    uow.commit()
    uow.session.expunge_all()

    reloaded = uow.companies.get_or_raise(company.id)
    assert reloaded.legal_name == company.legal_name
    assert reloaded.created_at.tzinfo is UTC
    assert reloaded.updated_at >= reloaded.created_at


def test_invalid_cnpj_is_rejected_before_database() -> None:
    with pytest.raises(InvalidCnpjError):
        Company(legal_name="X", cnpj="12.345.678/0001-00")


def test_duplicate_company_cnpj_violates_unique(factory: Factory) -> None:
    company = factory.company()
    with pytest.raises(IntegrityViolationError):
        factory.company(cnpj=company.cnpj)


def test_receivable_persists_all_required_fields(
    uow: SqlAlchemyUnitOfWork, factory: Factory
) -> None:
    factoring = factory.factoring_company()
    customer = factory.customer()
    invoice = factory.invoice(customer)
    receivable = factory.receivable(
        customer,
        invoice_id=invoice.id,
        factoring_company_id=factoring.id,
        original_amount=Decimal("1234.56"),
        open_balance=Decimal("234.56"),
    )
    uow.commit()
    uow.session.expunge_all()

    loaded = uow.receivables.get_or_raise(receivable.id)
    assert loaded.erp_external_id == receivable.erp_external_id
    assert loaded.title_number == receivable.title_number
    assert loaded.invoice_number == receivable.invoice_number
    assert loaded.customer.id == customer.id
    assert loaded.customer_cnpj == customer.cnpj
    assert loaded.issue_date == TODAY
    assert loaded.due_date == TODAY + timedelta(days=30)
    assert loaded.original_amount == Decimal("1234.56")
    assert loaded.open_balance == Decimal("234.56")
    assert loaded.status is ReceivableStatus.OPEN
    assert loaded.factoring_company is not None
    assert loaded.factoring_company.id == factoring.id
    assert loaded.invoice is not None
    assert loaded.invoice.number == invoice.number


@pytest.mark.parametrize(
    "overrides",
    [
        {"original_amount": Decimal("0.00"), "open_balance": Decimal("0.00")},
        {"open_balance": Decimal("-1.00")},
        {"open_balance": Decimal("1000.01")},
        {"due_date": TODAY - timedelta(days=1)},
    ],
    ids=["valor-zero", "saldo-negativo", "saldo-maior-que-valor", "vencimento-antes-emissao"],
)
def test_receivable_check_constraints(factory: Factory, overrides: dict[str, object]) -> None:
    customer = factory.customer()
    with pytest.raises(IntegrityViolationError):
        factory.receivable(customer, **overrides)


def test_receivable_erp_id_is_unique_per_company(factory: Factory) -> None:
    customer = factory.customer()
    factory.receivable(customer, erp_external_id="ERP-X")
    with pytest.raises(IntegrityViolationError):
        factory.receivable(customer, erp_external_id="ERP-X")


def test_receivable_queries(uow: SqlAlchemyUnitOfWork, factory: Factory) -> None:
    customer = factory.customer()
    early = factory.receivable(customer, due_date=TODAY + timedelta(days=5))
    late = factory.receivable(customer, due_date=TODAY + timedelta(days=60))
    paid = factory.receivable(customer, status=ReceivableStatus.PAID)

    assert uow.receivables.get_by_erp_id(customer.company_id, early.erp_external_id) is early
    assert list(uow.receivables.list_by_status(ReceivableStatus.OPEN)) == [early, late]
    assert list(
        uow.receivables.list_by_status(ReceivableStatus.PAID, company_id=customer.company_id)
    ) == [paid]
    window = uow.receivables.list_due_between(TODAY, TODAY + timedelta(days=30))
    assert set(window) == {early, paid}


def test_customer_with_receivables_cannot_be_deleted(factory: Factory) -> None:
    customer = factory.customer()
    factory.receivable(customer)
    with pytest.raises(IntegrityViolationError):
        factory.uow.customers.delete(customer)


def test_customer_lookups_and_unique_cnpj_per_company(factory: Factory) -> None:
    customer = factory.customer()
    repo = factory.uow.customers
    assert repo.get_by_cnpj(customer.company_id, customer.cnpj) is customer
    assert repo.get_by_erp_id(customer.company_id, customer.erp_customer_id or "") is customer

    other_company = factory.company()
    factory.customer(other_company, cnpj=customer.cnpj)  # mesmo CNPJ em outra empresa: ok
    with pytest.raises(IntegrityViolationError):
        factory.customer(
            factory.uow.companies.get_or_raise(customer.company_id), cnpj=customer.cnpj
        )


def test_invoice_unique_number_and_lookup(factory: Factory) -> None:
    invoice = factory.invoice(number="500", series="2")
    repo = factory.uow.invoices
    assert repo.get_by_number(invoice.company_id, "500", "2") is invoice
    customer = factory.uow.customers.get_or_raise(invoice.customer_id)
    with pytest.raises(IntegrityViolationError):
        factory.invoice(customer, number="500", series="2")


def test_document_linked_to_receivable(uow: SqlAlchemyUnitOfWork, factory: Factory) -> None:
    receivable = factory.receivable()
    document = uow.documents.add(
        Document(
            company_id=receivable.company_id,
            receivable_id=receivable.id,
            document_type=DocumentType.INVOICE_XML,
            file_name="nfe.xml",
            storage_path="nfe/2026/nfe.xml",
            mime_type="application/xml",
            size_bytes=2048,
            sha256="a" * 64,
        )
    )
    assert list(uow.documents.list_for_receivable(receivable.id)) == [document]

    with pytest.raises(IntegrityViolationError):
        uow.documents.add(
            Document(
                company_id=receivable.company_id,
                document_type=DocumentType.OTHER,
                file_name="copia.xml",
                storage_path="x",
                mime_type="application/xml",
                size_bytes=1,
                sha256="a" * 64,
            )
        )


def test_processing_run_and_validation_history(uow: SqlAlchemyUnitOfWork, factory: Factory) -> None:
    receivable = factory.receivable()
    run = uow.processing_runs.add(ProcessingRun(run_type=ProcessingType.VALIDATION))
    assert run.status is ProcessingStatus.PENDING
    assert run.records_processed == 0

    details = {"campo": "cnpj", "esperado": "14 dígitos", "valores": [1, 2]}
    uow.validation_history.add(
        ValidationHistory(
            receivable_id=receivable.id,
            processing_run_id=run.id,
            rule_code="CNPJ_VALIDO",
            result=ValidationResult.FAILED,
            details=details,
        )
    )
    uow.commit()
    uow.session.expunge_all()

    history = uow.validation_history.list_for_receivable(receivable.id)
    assert [h.details for h in history] == [details]
    assert [r.id for r in uow.processing_runs.list_recent(run_type=ProcessingType.VALIDATION)] == [
        run.id
    ]


def test_processing_run_counters_must_be_non_negative(uow: SqlAlchemyUnitOfWork) -> None:
    with pytest.raises(IntegrityViolationError):
        uow.processing_runs.add(ProcessingRun(run_type=ProcessingType.REPORT, records_failed=-1))


def test_approval_requires_decided_at_when_decided(factory: Factory) -> None:
    bordero = factory.bordero(factory.company())
    user = factory.user()
    with pytest.raises(IntegrityViolationError):
        factory.uow.approvals.add(
            Approval(bordero_id=bordero.id, user_id=user.id, decision=ApprovalDecision.APPROVED)
        )


def test_approval_unique_per_user_and_bordero(factory: Factory) -> None:
    bordero = factory.bordero(factory.company())
    user = factory.user()
    factory.uow.approvals.add(Approval(bordero_id=bordero.id, user_id=user.id))
    assert len(factory.uow.approvals.list_for_bordero(bordero.id)) == 1
    with pytest.raises(IntegrityViolationError):
        factory.uow.approvals.add(Approval(bordero_id=bordero.id, user_id=user.id))


def test_user_lookup_and_unique_username(factory: Factory) -> None:
    user = factory.user(username="maria")
    assert factory.uow.users.get_by_username("maria") is user
    with pytest.raises(IntegrityViolationError):
        factory.user(username="maria")


def test_audit_log_is_append_only(uow: SqlAlchemyUnitOfWork, factory: Factory) -> None:
    user = factory.user()
    entry = uow.audit_logs.add(
        AuditLog(
            user_id=user.id,
            action=AuditAction.UPDATE,
            entity_type="receivable",
            entity_id="123",
            changes={"status": ["open", "paid"]},
        )
    )
    assert list(uow.audit_logs.list_for_entity("receivable", "123")) == [entry]
    assert not hasattr(uow.audit_logs, "update")
    assert not hasattr(uow.audit_logs, "delete")
    assert not hasattr(uow.validation_history, "delete")
