"""Erros da camada de persistência."""

from __future__ import annotations

from typing import TYPE_CHECKING

from factoring_automation.core.exceptions import FactoringAutomationError

if TYPE_CHECKING:
    from uuid import UUID


class PersistenceError(FactoringAutomationError):
    """Falha genérica de acesso a dados."""


class EntityNotFoundError(PersistenceError):
    """Entidade não encontrada pelo identificador."""

    def __init__(self, entity_name: str, entity_id: UUID) -> None:
        super().__init__(f"{entity_name} {entity_id} não encontrado(a).")
        self.entity_name = entity_name
        self.entity_id = entity_id


class IntegrityViolationError(PersistenceError):
    """Violação de restrição do banco (unicidade, FK, CHECK).

    Após este erro a transação corrente deve ser desfeita (``rollback``).
    """
