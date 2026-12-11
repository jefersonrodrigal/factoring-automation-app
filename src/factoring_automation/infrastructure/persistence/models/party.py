"""Participantes: empresa (cedente), clientes (sacados) e empresas de factoring."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from factoring_automation.infrastructure.persistence.base import (
    Base,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.models._cnpj import validate_cnpj

CNPJ_CHECK = "length(cnpj) = 14"

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.models.receivable import Receivable


class Company(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Empresa usuária do sistema: dona dos recebíveis (cedente)."""

    __tablename__ = "companies"
    __table_args__ = (CheckConstraint(CNPJ_CHECK, name="cnpj_length"),)

    legal_name: Mapped[str] = mapped_column(String(255))
    trade_name: Mapped[str | None] = mapped_column(String(255))
    cnpj: Mapped[str] = mapped_column(String(14), unique=True)
    # Código da empresa no ERP (ex.: codEmp do Senior). Etapa 03.
    erp_company_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    customers: Mapped[list[Customer]] = relationship(back_populates="company")

    _validate_cnpj = validates("cnpj")(validate_cnpj)


class Customer(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Cliente da empresa (sacado dos recebíveis)."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("company_id", "cnpj"),
        UniqueConstraint("company_id", "erp_customer_id"),
        CheckConstraint(CNPJ_CHECK, name="cnpj_length"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    erp_customer_id: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255))
    cnpj: Mapped[str] = mapped_column(String(14), index=True)
    email: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    company: Mapped[Company] = relationship(back_populates="customers")
    receivables: Mapped[list[Receivable]] = relationship(back_populates="customer")

    _validate_cnpj = validates("cnpj")(validate_cnpj)


class FactoringCompany(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Empresa de factoring/FIDC que adquire os recebíveis."""

    __tablename__ = "factoring_companies"
    __table_args__ = (CheckConstraint(CNPJ_CHECK, name="cnpj_length"),)

    legal_name: Mapped[str] = mapped_column(String(255))
    trade_name: Mapped[str | None] = mapped_column(String(255))
    cnpj: Mapped[str] = mapped_column(String(14), unique=True)
    contact_email: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    _validate_cnpj = validates("cnpj")(validate_cnpj)
