"""Regras de composição de borderô.

As regras dependem apenas de *Protocols* (tipagem estrutural): qualquer objeto com
os atributos esperados (modelos ORM, DTOs, entidades futuras) pode ser verificado,
sem que o domínio conheça a camada de persistência.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from factoring_automation.domain.enums import BorderoStatus, ReceivableStatus
from factoring_automation.domain.exceptions import (
    BorderoNotEditableError,
    IncompatibleReceivableError,
)

if TYPE_CHECKING:
    from decimal import Decimal
    from uuid import UUID


class BorderoView(Protocol):
    """Atributos de borderô necessários às regras."""

    @property
    def id(self) -> UUID: ...
    @property
    def company_id(self) -> UUID: ...
    @property
    def factoring_company_id(self) -> UUID: ...
    @property
    def status(self) -> BorderoStatus: ...


class ReceivableView(Protocol):
    """Atributos de recebível necessários às regras."""

    @property
    def id(self) -> UUID: ...
    @property
    def company_id(self) -> UUID: ...
    @property
    def factoring_company_id(self) -> UUID | None: ...
    @property
    def status(self) -> ReceivableStatus: ...
    @property
    def open_balance(self) -> Decimal: ...


def ensure_bordero_is_editable(bordero: BorderoView) -> None:
    """Itens só podem ser incluídos ou removidos enquanto o borderô é rascunho."""
    if not bordero.status.is_editable:
        raise BorderoNotEditableError(bordero.id, bordero.status.value)


def ensure_receivable_is_eligible(bordero: BorderoView, receivable: ReceivableView) -> None:
    """Valida se o recebível é compatível com a operação do borderô.

    Raises:
        BorderoNotEditableError: borderô fora de rascunho.
        IncompatibleReceivableError: empresa diferente, já cedido a outra factoring,
            status diferente de ``OPEN`` ou sem saldo em aberto.
    """
    ensure_bordero_is_editable(bordero)

    if receivable.company_id != bordero.company_id:
        raise IncompatibleReceivableError(receivable.id, "pertence a outra empresa")
    if (
        receivable.factoring_company_id is not None
        and receivable.factoring_company_id != bordero.factoring_company_id
    ):
        raise IncompatibleReceivableError(
            receivable.id, "já está associado a outra empresa de factoring"
        )
    if receivable.status is not ReceivableStatus.OPEN:
        raise IncompatibleReceivableError(
            receivable.id, f"status {receivable.status.value!r} não permite inclusão"
        )
    if receivable.open_balance <= 0:
        raise IncompatibleReceivableError(receivable.id, "não possui saldo em aberto")
