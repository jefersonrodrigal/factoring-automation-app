"""Base declarativa, convenção de nomes e mixins comuns aos modelos."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import MetaData, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from factoring_automation.infrastructure.persistence.types import UtcDateTime, utcnow

# Nomes determinísticos de constraints: essenciais para migrations reproduzíveis
# (o Alembic precisa do nome para alterar/remover constraints).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base de todos os modelos ORM."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UuidPrimaryKeyMixin:
    """Chave primária UUID v4 (gerada na aplicação; nativa no PostgreSQL)."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, sort_order=-100
    )


class CreatedAtMixin:
    """Registro de criação (para entidades imutáveis/append-only)."""

    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=utcnow, nullable=False, sort_order=100
    )


class TimestampMixin(CreatedAtMixin):
    """Registro de criação e última alteração."""

    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=utcnow, onupdate=utcnow, nullable=False, sort_order=101
    )
