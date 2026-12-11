"""Relatório de uma importação/sincronização."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from factoring_automation.domain.finance import RecordIssue
    from factoring_automation.domain.finance.import_run import (
        ImportCounters,
        ImportOutcome,
        ImportRunInfo,
        ImportSource,
    )


@dataclass(frozen=True, slots=True)
class ImportReport:
    """Resultado apresentado ao usuário (e reconstruível a partir do histórico)."""

    run_id: UUID
    source: ImportSource
    outcome: ImportOutcome | None
    counters: ImportCounters
    started_at: datetime
    finished_at: datetime | None
    reprocess_of: UUID | None = None
    error_message: str | None = None
    issues: tuple[RecordIssue, ...] = field(default=())

    @property
    def duration_seconds(self) -> float | None:
        """Duração do processamento em segundos."""
        if self.finished_at is None:
            return None
        return (self.finished_at - self.started_at).total_seconds()

    def issues_by_line(self) -> dict[int, list[RecordIssue]]:
        """Inconsistências agrupadas por linha do arquivo."""
        grouped: dict[int, list[RecordIssue]] = {}
        for issue in self.issues:
            if issue.location.line_number is not None:
                grouped.setdefault(issue.location.line_number, []).append(issue)
        return grouped

    def issues_by_title(self) -> dict[str, list[RecordIssue]]:
        """Inconsistências agrupadas por título (chave ERP)."""
        grouped: dict[str, list[RecordIssue]] = {}
        for issue in self.issues:
            if issue.title_key:
                grouped.setdefault(issue.title_key, []).append(issue)
        return grouped

    @classmethod
    def from_run(cls, info: ImportRunInfo, issues: tuple[RecordIssue, ...]) -> ImportReport:
        """Monta o relatório a partir do histórico persistido."""
        return cls(
            run_id=info.run_id,
            source=info.source,
            outcome=info.outcome,
            counters=info.counters,
            started_at=info.started_at,
            finished_at=info.finished_at,
            reprocess_of=info.reprocess_of,
            error_message=info.error_message,
            issues=issues,
        )
