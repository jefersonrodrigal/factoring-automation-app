"""Notas fiscais e recebíveis (títulos)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from factoring_automation.domain.enums import ReceivableStatus
from factoring_automation.infrastructure.persistence.base import (
    Base,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.models._cnpj import validate_cnpj
from factoring_automation.infrastructure.persistence.types import (
    JsonDocument,
    Money,
    UtcDateTime,
    str_enum,
)

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.models.party import (
        Company,
        Customer,
        FactoringCompany,
    )


class Invoice(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Nota fiscal emitida pela empresa e que origina recebíveis."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("company_id", "number", "series"),
        CheckConstraint("total_amount > 0", name="total_amount_positive"),
        CheckConstraint("access_key IS NULL OR length(access_key) = 44", name="access_key_length"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    number: Mapped[str] = mapped_column(String(32))
    series: Mapped[str] = mapped_column(String(8), default="1")
    access_key: Mapped[str | None] = mapped_column(String(44), unique=True)
    issue_date: Mapped[date] = mapped_column(Date)
    total_amount: Mapped[Decimal] = mapped_column(Money)

    customer: Mapped[Customer] = relationship()
    receivables: Mapped[list[Receivable]] = relationship(back_populates="invoice")


class Receivable(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Recebível (título/duplicata) importado do ERP.

    ``customer_cnpj`` e ``invoice_number`` são cópias dos dados do ERP no momento
    da importação, preservando o título como foi recebido mesmo que o cadastro mude.
    """

    __tablename__ = "receivables"
    __table_args__ = (
        UniqueConstraint("company_id", "erp_external_id"),
        CheckConstraint("original_amount > 0", name="original_amount_positive"),
        CheckConstraint("open_balance >= 0", name="open_balance_non_negative"),
        CheckConstraint("open_balance <= original_amount", name="open_balance_le_original"),
        CheckConstraint("due_date >= issue_date", name="due_date_after_issue"),
        CheckConstraint("length(customer_cnpj) = 14", name="customer_cnpj_length"),
        Index("ix_receivables_company_id_title_number", "company_id", "title_number"),
        Index("ix_receivables_status_due_date", "status", "due_date"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), index=True
    )
    factoring_company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("factoring_companies.id", ondelete="RESTRICT"), index=True
    )
    erp_external_id: Mapped[str] = mapped_column(String(64))
    title_number: Mapped[str] = mapped_column(String(32))
    # Opcional desde a Etapa 03: títulos do ERP podem não ter nota fiscal vinculada.
    invoice_number: Mapped[str | None] = mapped_column(String(32))
    customer_cnpj: Mapped[str] = mapped_column(String(14))
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    original_amount: Mapped[Decimal] = mapped_column(Money)
    open_balance: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[ReceivableStatus] = mapped_column(
        str_enum(ReceivableStatus, "receivable_status"), default=ReceivableStatus.OPEN
    )

    # --- Integração com ERP (Etapa 03): campos originais preservados -------------
    erp_company_code: Mapped[str | None] = mapped_column(String(16))
    erp_branch_code: Mapped[str | None] = mapped_column(String(16))
    erp_title_type: Mapped[str | None] = mapped_column(String(8))
    erp_customer_code: Mapped[str | None] = mapped_column(String(32))
    invoice_series: Mapped[str | None] = mapped_column(String(8))
    installment_number: Mapped[str | None] = mapped_column(String(16))
    erp_status: Mapped[str | None] = mapped_column(String(8))
    erp_previous_status: Mapped[str | None] = mapped_column(String(8))
    billing_reference: Mapped[dict[str, str] | None] = mapped_column(JsonDocument)
    source_identifiers: Mapped[dict[str, str] | None] = mapped_column(JsonDocument)
    erp_updated_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    erp_record_hash: Mapped[str | None] = mapped_column(String(64))
    erp_source: Mapped[str | None] = mapped_column(String(32))
    last_import_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("erp_import_batches.id", ondelete="SET NULL"), index=True
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    company: Mapped[Company] = relationship()
    customer: Mapped[Customer] = relationship(back_populates="receivables")
    invoice: Mapped[Invoice | None] = relationship(back_populates="receivables")
    factoring_company: Mapped[FactoringCompany | None] = relationship()

    _validate_cnpj = validates("customer_cnpj")(validate_cnpj)
