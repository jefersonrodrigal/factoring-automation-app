"""Histórico da integração com ERP: lotes de importação, inconsistências, alterações
financeiras, checkpoints e bloqueios de concorrência."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from factoring_automation.domain.enums import ReceivableStatus
from factoring_automation.domain.finance import IssueSeverity
from factoring_automation.domain.finance.import_run import ImportOutcome, SourceType
from factoring_automation.infrastructure.persistence.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import (
    Money,
    UtcDateTime,
    str_enum,
)

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.models.processing import (
        ProcessingRun,
    )

COUNTER_COLUMNS = (
    "received",
    "valid",
    "invalid",
    "new",
    "updated",
    "unchanged",
    "duplicated",
    "errors",
    "warnings",
    "blank_lines",
)


class ErpImportBatch(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Detalhe de uma importação/sincronização (1:1 com ``processing_runs``).

    Status, início e fim ficam na execução de processamento (reutilizada da Etapa 02).
    """

    __tablename__ = "erp_import_batches"
    __table_args__ = (
        *(CheckConstraint(f"{c} >= 0", name=f"{c}_non_negative") for c in COUNTER_COLUMNS),
        Index("ix_erp_import_batches_file_sha256", "file_sha256"),
    )

    processing_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="RESTRICT"), unique=True
    )
    reprocess_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("erp_import_batches.id", ondelete="RESTRICT"), index=True
    )
    source_type: Mapped[SourceType] = mapped_column(str_enum(SourceType, "source_type"))
    source_name: Mapped[str] = mapped_column(String(255))
    scope: Mapped[str] = mapped_column(String(255), index=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    outcome: Mapped[ImportOutcome | None] = mapped_column(str_enum(ImportOutcome, "import_outcome"))
    checkpoint_before: Mapped[str | None] = mapped_column(String(255))
    checkpoint_after: Mapped[str | None] = mapped_column(String(255))
    received: Mapped[int] = mapped_column(Integer, default=0)
    valid: Mapped[int] = mapped_column(Integer, default=0)
    invalid: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    duplicated: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    warnings: Mapped[int] = mapped_column(Integer, default=0)
    blank_lines: Mapped[int] = mapped_column(Integer, default=0)

    processing_run: Mapped[ProcessingRun] = relationship()


class ErpImportIssue(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Inconsistência individualizada por linha e/ou título (append-only)."""

    __tablename__ = "erp_import_issues"
    __table_args__ = (Index("ix_erp_import_issues_batch_id_line", "batch_id", "line_number"),)

    batch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("erp_import_batches.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    line_number: Mapped[int | None] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(255))
    title_key: Mapped[str | None] = mapped_column(String(128), index=True)
    field_name: Mapped[str | None] = mapped_column(String(64))
    code: Mapped[str] = mapped_column(String(64))
    severity: Mapped[IssueSeverity] = mapped_column(str_enum(IssueSeverity, "issue_severity"))
    message: Mapped[str] = mapped_column(Text)


class FinancialChangeLog(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Rastro de toda criação/alteração de valor original, saldo ou situação (append-only).

    Valores ``previous_*`` nulos indicam a criação do título localmente.
    """

    __tablename__ = "financial_change_logs"
    __table_args__ = (
        Index("ix_financial_change_logs_receivable_id_created_at", "receivable_id", "created_at"),
    )

    receivable_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receivables.id", ondelete="RESTRICT")
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("erp_import_batches.id", ondelete="RESTRICT"), index=True
    )
    erp_title_key: Mapped[str] = mapped_column(String(128), index=True)
    source_type: Mapped[SourceType] = mapped_column(str_enum(SourceType, "change_source_type"))
    previous_original_amount: Mapped[Decimal | None] = mapped_column(Money)
    new_original_amount: Mapped[Decimal] = mapped_column(Money)
    previous_open_balance: Mapped[Decimal | None] = mapped_column(Money)
    new_open_balance: Mapped[Decimal] = mapped_column(Money)
    previous_erp_status: Mapped[str | None] = mapped_column(String(8))
    new_erp_status: Mapped[str] = mapped_column(String(8))
    previous_status: Mapped[ReceivableStatus | None] = mapped_column(
        str_enum(ReceivableStatus, "previous_receivable_status")
    )
    new_status: Mapped[ReceivableStatus] = mapped_column(
        str_enum(ReceivableStatus, "new_receivable_status")
    )


class SyncCheckpoint(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Último ponto processado com sucesso por escopo de sincronização."""

    __tablename__ = "sync_checkpoints"

    scope: Mapped[str] = mapped_column(String(255), unique=True)
    value: Mapped[str] = mapped_column(String(255))
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("erp_import_batches.id", ondelete="SET NULL")
    )


class ImportLock(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Bloqueio de concorrência (portável entre PostgreSQL e SQLite)."""

    __tablename__ = "import_locks"

    name: Mapped[str] = mapped_column(String(255), unique=True)
    owner: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
