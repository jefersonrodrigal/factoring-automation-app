"""Execuções de processamento e histórico de validações."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from factoring_automation.domain.enums import ProcessingStatus, ProcessingType, ValidationResult
from factoring_automation.infrastructure.persistence.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import (
    JsonDocument,
    UtcDateTime,
    str_enum,
)


class ProcessingRun(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Uma execução de rotina (importação do ERP, validação, envio de borderô...)."""

    __tablename__ = "processing_runs"
    __table_args__ = (
        CheckConstraint("records_processed >= 0", name="records_processed_non_negative"),
        CheckConstraint("records_failed >= 0", name="records_failed_non_negative"),
        CheckConstraint(
            "finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at",
            name="finished_after_started",
        ),
        Index("ix_processing_runs_run_type_status", "run_type", "status"),
    )

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    run_type: Mapped[ProcessingType] = mapped_column(str_enum(ProcessingType, "processing_type"))
    status: Mapped[ProcessingStatus] = mapped_column(
        str_enum(ProcessingStatus, "processing_status"), default=ProcessingStatus.PENDING
    )
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    records_processed: Mapped[int] = mapped_column(Integer, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)

    validations: Mapped[list[ValidationHistory]] = relationship(back_populates="processing_run")


class ValidationHistory(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Resultado de uma regra de validação aplicada a um recebível (append-only)."""

    __tablename__ = "validation_history"
    __table_args__ = (
        Index("ix_validation_history_receivable_id_created_at", "receivable_id", "created_at"),
    )

    receivable_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receivables.id", ondelete="CASCADE")
    )
    processing_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="SET NULL"), index=True
    )
    rule_code: Mapped[str] = mapped_column(String(64), index=True)
    result: Mapped[ValidationResult] = mapped_column(
        str_enum(ValidationResult, "validation_result")
    )
    message: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JsonDocument)

    processing_run: Mapped[ProcessingRun | None] = relationship(back_populates="validations")
