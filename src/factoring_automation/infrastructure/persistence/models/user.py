"""Usuários do sistema."""

from __future__ import annotations

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from factoring_automation.domain.enums import UserRole
from factoring_automation.infrastructure.persistence.base import (
    Base,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import str_enum


class User(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Usuário (operador, aprovador, administrador)."""

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(str_enum(UserRole, "user_role"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
