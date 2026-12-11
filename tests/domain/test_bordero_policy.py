"""Testes das regras de composição de borderô (sem banco de dados)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

import pytest

from factoring_automation.domain.enums import BorderoStatus, ReceivableStatus
from factoring_automation.domain.exceptions import (
    BorderoNotEditableError,
    IncompatibleReceivableError,
)
from factoring_automation.domain.policies import ensure_receivable_is_eligible

COMPANY = uuid.uuid4()
FACTORING = uuid.uuid4()


@dataclass
class FakeBordero:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    company_id: uuid.UUID = COMPANY
    factoring_company_id: uuid.UUID = FACTORING
    status: BorderoStatus = BorderoStatus.DRAFT


@dataclass
class FakeReceivable:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    company_id: uuid.UUID = COMPANY
    factoring_company_id: uuid.UUID | None = None
    status: ReceivableStatus = ReceivableStatus.OPEN
    open_balance: Decimal = Decimal("100.00")


def test_eligible_receivable_passes() -> None:
    ensure_receivable_is_eligible(FakeBordero(), FakeReceivable())
    ensure_receivable_is_eligible(FakeBordero(), FakeReceivable(factoring_company_id=FACTORING))


@pytest.mark.parametrize(
    "receivable",
    [
        FakeReceivable(company_id=uuid.uuid4()),
        FakeReceivable(factoring_company_id=uuid.uuid4()),
        FakeReceivable(status=ReceivableStatus.PAID),
        FakeReceivable(status=ReceivableStatus.IN_BORDERO),
        FakeReceivable(open_balance=Decimal("0.00")),
    ],
    ids=["outra-empresa", "outra-factoring", "pago", "em-bordero", "sem-saldo"],
)
def test_incompatible_receivable_is_rejected(receivable: FakeReceivable) -> None:
    with pytest.raises(IncompatibleReceivableError):
        ensure_receivable_is_eligible(FakeBordero(), receivable)


@pytest.mark.parametrize("status", [s for s in BorderoStatus if s is not BorderoStatus.DRAFT])
def test_only_draft_bordero_accepts_items(status: BorderoStatus) -> None:
    with pytest.raises(BorderoNotEditableError):
        ensure_receivable_is_eligible(FakeBordero(status=status), FakeReceivable())
