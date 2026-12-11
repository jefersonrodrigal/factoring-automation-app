"""Proteções contra alteração/exclusão silenciosa de histórico.

Registros de histórico (auditoria, validações, alterações financeiras, inconsistências
de importação) são *append-only*: qualquer ``UPDATE``/``DELETE`` via ORM é recusado.
Lotes de importação podem ser atualizados (contadores/status), mas nunca excluídos.

Observação: comandos SQL diretos (fora do ORM) não passam por estes eventos; a
proteção equivalente no banco (triggers/permissões) é recomendada em produção.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event

from factoring_automation.infrastructure.persistence.exceptions import PersistenceError
from factoring_automation.infrastructure.persistence.models import (
    AuditLog,
    ErpImportBatch,
    ErpImportIssue,
    FinancialChangeLog,
    ValidationHistory,
)

APPEND_ONLY_MODELS: tuple[type[Any], ...] = (
    AuditLog,
    ValidationHistory,
    ErpImportIssue,
    FinancialChangeLog,
)
NON_DELETABLE_MODELS: tuple[type[Any], ...] = (*APPEND_ONLY_MODELS, ErpImportBatch)


class HistoryProtectionError(PersistenceError):
    """Tentativa de alterar ou excluir histórico."""


def _block(operation: str) -> Any:
    def listener(_mapper: Any, _connection: Any, target: Any) -> None:
        raise HistoryProtectionError(
            f"{type(target).__name__} é histórico: {operation} não é permitido."
        )

    return listener


_registered = False


def install_history_guards() -> None:
    """Registra os eventos (idempotente)."""
    global _registered  # noqa: PLW0603
    if _registered:
        return
    for model in APPEND_ONLY_MODELS:
        event.listen(model, "before_update", _block("alteração"))
    for model in NON_DELETABLE_MODELS:
        event.listen(model, "before_delete", _block("exclusão"))
    _registered = True


install_history_guards()
