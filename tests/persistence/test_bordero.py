"""Regras de inclusão de recebíveis em borderôs (repositório + restrições do banco)."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from factoring_automation.domain.enums import BorderoStatus, ReceivableStatus
from factoring_automation.domain.exceptions import (
    BorderoNotEditableError,
    IncompatibleReceivableError,
    ReceivableAlreadyInBorderoError,
)
from factoring_automation.infrastructure.persistence import IntegrityViolationError
from factoring_automation.infrastructure.persistence.models import BorderoItem

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.models import Bordero, Receivable
    from tests.factories import Factory


@pytest.fixture
def scenario(factory: Factory) -> tuple[Bordero, Receivable]:
    customer = factory.customer()
    company = factory.uow.companies.get_or_raise(customer.company_id)
    return factory.bordero(company), factory.receivable(customer)


def test_add_receivable_creates_item_and_updates_status(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    item = factory.uow.borderos.add_receivable(bordero, receivable)

    assert item.amount == receivable.open_balance
    assert item.is_active
    assert receivable.status is ReceivableStatus.IN_BORDERO
    assert bordero.total_amount == Decimal("1000.00")
    assert factory.uow.borderos.get_by_number(bordero.factoring_company_id, bordero.number) is (
        bordero
    )


def test_bordero_has_many_receivables(factory: Factory) -> None:
    customer = factory.customer()
    bordero = factory.bordero(factory.uow.companies.get_or_raise(customer.company_id))
    for _ in range(3):
        factory.uow.borderos.add_receivable(bordero, factory.receivable(customer))

    assert len(bordero.items) == 3
    assert bordero.total_amount == Decimal("3000.00")


def test_same_receivable_twice_in_same_bordero_is_rejected(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    factory.uow.borderos.add_receivable(bordero, receivable)
    with pytest.raises(ReceivableAlreadyInBorderoError):
        factory.uow.borderos.add_receivable(bordero, receivable)


def test_receivable_cannot_be_in_two_active_borderos(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    factory.uow.borderos.add_receivable(bordero, receivable)
    other = factory.bordero(bordero.company)
    with pytest.raises(ReceivableAlreadyInBorderoError):
        factory.uow.borderos.add_receivable(other, receivable)


def test_cancelled_bordero_releases_receivables(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    factory.uow.borderos.add_receivable(bordero, receivable)
    factory.uow.borderos.cancel(bordero)

    assert bordero.status is BorderoStatus.CANCELLED
    assert receivable.status is ReceivableStatus.OPEN
    assert bordero.total_amount == Decimal("0.00")

    new_bordero = factory.bordero(bordero.company)
    factory.uow.borderos.add_receivable(new_bordero, receivable)
    reloaded = factory.uow.receivables.get_or_raise(receivable.id)
    assert reloaded.status is ReceivableStatus.IN_BORDERO


def test_remove_receivable_from_draft(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    factory.uow.borderos.add_receivable(bordero, receivable)
    factory.uow.borderos.remove_receivable(bordero, receivable)

    assert bordero.items == []
    assert receivable.status is ReceivableStatus.OPEN
    assert factory.uow.borderos.find_active_item(receivable.id) is None


def test_non_draft_bordero_is_not_editable(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    bordero.status = BorderoStatus.SUBMITTED
    with pytest.raises(BorderoNotEditableError):
        factory.uow.borderos.add_receivable(bordero, receivable)
    with pytest.raises(BorderoNotEditableError):
        factory.uow.borderos.remove_receivable(bordero, receivable)


def test_receivable_from_other_company_is_incompatible(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, _ = scenario
    foreign = factory.receivable()  # cliente de outra empresa
    with pytest.raises(IncompatibleReceivableError):
        factory.uow.borderos.add_receivable(bordero, foreign)


def test_receivable_assigned_to_other_factoring_is_incompatible(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    receivable.factoring_company_id = factory.factoring_company().id
    with pytest.raises(IncompatibleReceivableError):
        factory.uow.borderos.add_receivable(bordero, receivable)


def test_database_blocks_duplicate_item_in_same_bordero(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    """Rede de segurança: mesmo ignorando o repositório, o banco recusa duplicidade."""
    bordero, receivable = scenario
    session = factory.uow.session
    session.add(
        BorderoItem(bordero=bordero, receivable=receivable, amount=Decimal(1), is_active=False)
    )
    session.flush()
    session.add(
        BorderoItem(bordero=bordero, receivable=receivable, amount=Decimal(1), is_active=False)
    )
    with pytest.raises(IntegrityViolationError):
        factory.uow.borderos.flush()


def test_database_blocks_receivable_in_two_active_borderos(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    """Índice único parcial: no máximo um item ativo por recebível."""
    bordero, receivable = scenario
    other = factory.bordero(bordero.company)
    session = factory.uow.session
    session.add(BorderoItem(bordero=bordero, receivable=receivable, amount=Decimal(1)))
    session.add(BorderoItem(bordero=other, receivable=receivable, amount=Decimal(1)))
    with pytest.raises(IntegrityViolationError):
        factory.uow.borderos.flush()


def test_inactive_items_do_not_block_new_operation(
    factory: Factory, scenario: tuple[Bordero, Receivable]
) -> None:
    bordero, receivable = scenario
    other = factory.bordero(bordero.company)
    session = factory.uow.session
    session.add(
        BorderoItem(bordero=bordero, receivable=receivable, amount=Decimal(1), is_active=False)
    )
    session.add(BorderoItem(bordero=other, receivable=receivable, amount=Decimal(1)))
    factory.uow.borderos.flush()
