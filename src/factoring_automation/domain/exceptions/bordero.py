"""Violações de regra na composição de borderôs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from factoring_automation.domain.exceptions.base import DomainError

if TYPE_CHECKING:
    from uuid import UUID


class BorderoNotEditableError(DomainError):
    """Tentativa de alterar itens de um borderô que não está em rascunho."""

    def __init__(self, bordero_id: UUID, status: str) -> None:
        super().__init__(f"Borderô {bordero_id} não é editável (status={status}).")
        self.bordero_id = bordero_id
        self.status = status


class ReceivableAlreadyInBorderoError(DomainError):
    """Recebível já incluído neste borderô ou em outro borderô ativo."""

    def __init__(self, receivable_id: UUID, bordero_id: UUID) -> None:
        super().__init__(f"Recebível {receivable_id} já está no borderô ativo {bordero_id}.")
        self.receivable_id = receivable_id
        self.bordero_id = bordero_id


class IncompatibleReceivableError(DomainError):
    """Recebível incompatível com a operação (empresa, factoring ou status)."""

    def __init__(self, receivable_id: UUID, reason: str) -> None:
        super().__init__(f"Recebível {receivable_id} incompatível com o borderô: {reason}")
        self.receivable_id = receivable_id
        self.reason = reason
