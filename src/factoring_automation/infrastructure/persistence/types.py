"""Tipos de coluna portáveis entre PostgreSQL e SQLite."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, override

from sqlalchemy import JSON, DateTime, Dialect, Enum, Numeric, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB

if TYPE_CHECKING:
    from enum import StrEnum

# Valores monetários: 15 dígitos com 2 casas (até 9.999.999.999.999,99).
Money = Numeric(15, 2, asdecimal=True)

# JSONB no PostgreSQL (indexável); JSON genérico nos demais bancos.
JsonDocument = JSON().with_variant(JSONB(), "postgresql")


class UtcDateTime(TypeDecorator[datetime]):
    """``DateTime`` com fuso que sempre grava e devolve datas em UTC.

    O SQLite não guarda fuso; este tipo garante objetos *aware* nos dois bancos.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    @override
    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datas persistidas devem ter fuso horário (use UTC).")
        return value.astimezone(UTC)

    @override
    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Enum persistido como VARCHAR + CHECK (evita ``CREATE TYPE`` e simplifica migrations)."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )


def utcnow() -> datetime:
    """Data/hora atual em UTC (default de colunas)."""
    return datetime.now(UTC)


__all__ = ["JsonDocument", "Money", "UtcDateTime", "str_enum", "utcnow"]
