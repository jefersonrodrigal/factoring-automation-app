"""Conceitos de uma execução de importação/sincronização."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from factoring_automation.domain.enums import UserRole


class SourceType(StrEnum):
    """Tipos de origem de dados financeiros."""

    CSV = "csv"
    XLSX = "xlsx"
    SENIOR_SOAP = "senior_soap"
    SIMULATOR = "simulator"


class ImportOutcome(StrEnum):
    """Resultado de uma execução."""

    SUCCEEDED = "succeeded"  # todos os registros válidos
    PARTIAL = "partial"  # parte dos registros com inconsistências
    FAILED = "failed"  # interrompida (ex.: falha de comunicação)


@dataclass(frozen=True, slots=True)
class ImportSource:
    """Descrição da origem dos dados de uma execução.

    ``scope`` delimita o controle de concorrência e o checkpoint
    (ex.: ``"file"`` ou ``"senior:emp=1:fil=1"``).
    """

    source_type: SourceType
    name: str
    scope: str
    sha256: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class Actor:
    """Quem solicitou a execução."""

    role: UserRole
    user_id: UUID | None = None


@dataclass(slots=True)
class ImportCounters:
    """Contadores apresentados no relatório da importação."""

    received: int = 0
    valid: int = 0
    invalid: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicated: int = 0
    errors: int = 0
    warnings: int = 0
    blank_lines: int = 0

    def as_dict(self) -> dict[str, int]:
        """Contadores como dicionário (ordem estável)."""
        return {f.name: getattr(self, f.name) for f in fields(self)}


@dataclass(frozen=True, slots=True)
class ImportRunInfo:
    """Dados persistidos de uma execução, para relatórios."""

    run_id: UUID
    source: ImportSource
    outcome: ImportOutcome | None
    counters: ImportCounters
    started_at: datetime
    finished_at: datetime | None
    reprocess_of: UUID | None = None
    error_message: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def duration_seconds(self) -> float | None:
        """Duração do processamento."""
        if self.finished_at is None:
            return None
        return (self.finished_at - self.started_at).total_seconds()
