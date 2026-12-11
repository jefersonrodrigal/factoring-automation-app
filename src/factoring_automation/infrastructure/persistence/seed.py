"""Dados fictícios para desenvolvimento local e demonstrações.

Todos os nomes, CNPJs e valores são inventados (CNPJs com dígitos verificadores
válidos, gerados a partir de bases sequenciais). A carga é idempotente: se a
empresa de demonstração já existir, nada é inserido.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from factoring_automation.core.logger import get_logger
from factoring_automation.domain.enums import ProcessingType, UserRole
from factoring_automation.domain.value_objects.cnpj import compute_check_digits
from factoring_automation.infrastructure.persistence.models import (
    Bordero,
    Company,
    Customer,
    FactoringCompany,
    Invoice,
    ProcessingRun,
    Receivable,
    User,
)

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.unit_of_work import (
        SqlAlchemyUnitOfWork,
    )

logger = get_logger(__name__)

DEMO_COMPANY_CNPJ_BASE = "112223330001"


def fake_cnpj(base: str) -> str:
    """Gera um CNPJ válido a partir de 12 dígitos-base."""
    return base + compute_check_digits(base)


@dataclass(frozen=True, slots=True)
class SeedSummary:
    """Quantidade de registros inseridos."""

    companies: int = 0
    customers: int = 0
    factoring_companies: int = 0
    users: int = 0
    invoices: int = 0
    receivables: int = 0
    borderos: int = 0


def seed_demo_data(uow: SqlAlchemyUnitOfWork, *, reference_date: date | None = None) -> SeedSummary:
    """Insere o conjunto de demonstração (sem ``commit``: o chamador decide)."""
    today = reference_date or date.today()
    if uow.companies.get_by_cnpj(fake_cnpj(DEMO_COMPANY_CNPJ_BASE)) is not None:
        logger.info("Dados de demonstração já existem; nada a fazer.")
        return SeedSummary()

    company = uow.companies.add(
        Company(
            legal_name="Indústria Demonstração Ltda.",
            trade_name="Demo Indústria",
            cnpj=fake_cnpj(DEMO_COMPANY_CNPJ_BASE),
        )
    )
    factoring = uow.factoring_companies.add(
        FactoringCompany(
            legal_name="Fomento Exemplo S.A.",
            trade_name="Fomento Exemplo",
            cnpj=fake_cnpj("998887770001"),
            contact_email="operacoes@fomento-exemplo.invalid",
        )
    )
    users = [
        User(
            username="operador",
            email="operador@demo.invalid",
            full_name="Operador Demo",
            role=UserRole.OPERATOR,
        ),
        User(
            username="aprovador",
            email="aprovador@demo.invalid",
            full_name="Aprovador Demo",
            role=UserRole.APPROVER,
        ),
    ]
    for user in users:
        uow.users.add(user)

    customers = [
        uow.customers.add(
            Customer(
                company_id=company.id,
                erp_customer_id=f"CLI-{n:04d}",
                name=f"Cliente Exemplo {n} Ltda.",
                cnpj=fake_cnpj(f"5555{n:04d}0001"),
                email=f"financeiro{n}@cliente.invalid",
            )
        )
        for n in range(1, 4)
    ]

    receivables: list[Receivable] = []
    for index, customer in enumerate(customers, start=1):
        amount = Decimal(1500 * index).quantize(Decimal("0.01"))
        invoice = uow.invoices.add(
            Invoice(
                company_id=company.id,
                customer_id=customer.id,
                number=f"{1000 + index}",
                series="1",
                issue_date=today - timedelta(days=10),
                total_amount=amount * 2,
            )
        )
        for installment in (1, 2):
            receivables.append(
                uow.receivables.add(
                    Receivable(
                        company_id=company.id,
                        customer_id=customer.id,
                        invoice_id=invoice.id,
                        erp_external_id=f"ERP-{invoice.number}-{installment}",
                        title_number=f"{invoice.number}/{installment}",
                        invoice_number=invoice.number,
                        customer_cnpj=customer.cnpj,
                        issue_date=invoice.issue_date,
                        due_date=today + timedelta(days=30 * installment),
                        original_amount=amount,
                        open_balance=amount,
                    )
                )
            )

    bordero = uow.borderos.add(
        Bordero(company_id=company.id, factoring_company_id=factoring.id, number="BD-0001")
    )
    for receivable in receivables[:2]:
        uow.borderos.add_receivable(bordero, receivable)

    uow.processing_runs.add(
        ProcessingRun(company_id=company.id, run_type=ProcessingType.ERP_IMPORT)
    )

    summary = SeedSummary(
        companies=1,
        customers=len(customers),
        factoring_companies=1,
        users=len(users),
        invoices=len(customers),
        receivables=len(receivables),
        borderos=1,
    )
    logger.info("Dados de demonstração inseridos: %s", summary)
    return summary
