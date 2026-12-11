"""Fábricas de dados fictícios para os testes de persistência."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from itertools import count
from typing import TYPE_CHECKING, Any

from factoring_automation.domain.enums import UserRole
from factoring_automation.infrastructure.persistence.models import (
    Bordero,
    Company,
    Customer,
    FactoringCompany,
    Invoice,
    Receivable,
    User,
)
from factoring_automation.infrastructure.persistence.seed import fake_cnpj

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.unit_of_work import (
        SqlAlchemyUnitOfWork,
    )

TODAY = date(2026, 1, 15)


class Factory:
    """Cria entidades válidas com valores únicos; ``overrides`` ajustam campos."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self._seq = count(1)

    def _next(self) -> int:
        return next(self._seq)

    def company(self, **overrides: Any) -> Company:
        n = self._next()
        data = {"legal_name": f"Empresa {n} Ltda.", "cnpj": fake_cnpj(f"1000{n:04d}0001")}
        return self.uow.companies.add(Company(**(data | overrides)))

    def factoring_company(self, **overrides: Any) -> FactoringCompany:
        n = self._next()
        data = {"legal_name": f"Factoring {n} S.A.", "cnpj": fake_cnpj(f"2000{n:04d}0001")}
        return self.uow.factoring_companies.add(FactoringCompany(**(data | overrides)))

    def customer(self, company: Company | None = None, **overrides: Any) -> Customer:
        n = self._next()
        company = company or self.company()
        data = {
            "company_id": company.id,
            "erp_customer_id": f"C{n}",
            "name": f"Cliente {n}",
            "cnpj": fake_cnpj(f"3000{n:04d}0001"),
        }
        return self.uow.customers.add(Customer(**(data | overrides)))

    def invoice(self, customer: Customer | None = None, **overrides: Any) -> Invoice:
        n = self._next()
        customer = customer or self.customer()
        data = {
            "company_id": customer.company_id,
            "customer_id": customer.id,
            "number": str(n),
            "issue_date": TODAY,
            "total_amount": Decimal("1000.00"),
        }
        return self.uow.invoices.add(Invoice(**(data | overrides)))

    def receivable(self, customer: Customer | None = None, **overrides: Any) -> Receivable:
        n = self._next()
        customer = customer or self.customer()
        data = {
            "company_id": customer.company_id,
            "customer_id": customer.id,
            "erp_external_id": f"ERP-{n}",
            "title_number": f"{n}/1",
            "invoice_number": str(n),
            "customer_cnpj": customer.cnpj,
            "issue_date": TODAY,
            "due_date": TODAY + timedelta(days=30),
            "original_amount": Decimal("1000.00"),
            "open_balance": Decimal("1000.00"),
        }
        return self.uow.receivables.add(Receivable(**(data | overrides)))

    def bordero(
        self,
        company: Company,
        factoring_company: FactoringCompany | None = None,
        **overrides: Any,
    ) -> Bordero:
        n = self._next()
        factoring_company = factoring_company or self.factoring_company()
        data = {
            "company_id": company.id,
            "factoring_company_id": factoring_company.id,
            "number": f"BD-{n}",
        }
        return self.uow.borderos.add(Bordero(**(data | overrides)))

    def user(self, **overrides: Any) -> User:
        n = self._next()
        data = {
            "username": f"user{n}",
            "email": f"user{n}@test.invalid",
            "full_name": f"Usuário {n}",
            "role": UserRole.OPERATOR,
        }
        return self.uow.users.add(User(**(data | overrides)))
