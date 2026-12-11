"""Documentos (arquivos) vinculados a recebíveis, notas fiscais ou borderôs."""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from factoring_automation.domain.enums import DocumentType
from factoring_automation.infrastructure.persistence.base import (
    Base,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import str_enum


class Document(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Metadados de um arquivo armazenado; o conteúdo fica no file storage."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("company_id", "sha256"),
        CheckConstraint("size_bytes >= 0", name="size_bytes_non_negative"),
        CheckConstraint("length(sha256) = 64", name="sha256_length"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    receivable_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("receivables.id", ondelete="SET NULL"), index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), index=True
    )
    bordero_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("borderos.id", ondelete="SET NULL"), index=True
    )
    document_type: Mapped[DocumentType] = mapped_column(str_enum(DocumentType, "document_type"))
    file_name: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(1024))
    mime_type: Mapped[str] = mapped_column(String(127))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
