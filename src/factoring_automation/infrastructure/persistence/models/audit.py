"""Log de auditoria (append-only)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from factoring_automation.domain.enums import AuditAction
from factoring_automation.infrastructure.persistence.base import (
    Base,
    CreatedAtMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import JsonDocument, str_enum


class AuditLog(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Registro imutável de uma alteração feita no sistema."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_entity_type_entity_id", "entity_type", "entity_id"),
        Index("ix_audit_logs_created_at", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[AuditAction] = mapped_column(str_enum(AuditAction, "audit_action"))
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(64))
    changes: Mapped[dict[str, Any] | None] = mapped_column(JsonDocument)
