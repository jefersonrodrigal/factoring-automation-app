"""Modelo financeiro interno, validação, diferenças e políticas de sincronização."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from factoring_automation.domain.enums import ReceivableStatus, UserRole
from factoring_automation.domain.exceptions import PermissionDeniedError
from factoring_automation.domain.finance import (
    FinancialTitle,
    StoredTitle,
    TitleKey,
    diff_financial,
    validate_title,
)
from factoring_automation.domain.policies import ensure_can_import, resolve_internal_status
from tests.erp_samples import CNPJ_A

KEY = TitleKey("1", "1", "DP", "123")


def make_title(**overrides: object) -> FinancialTitle:
    data: dict[str, object] = {
        "key": KEY,
        "invoice_number": "9001",
        "customer_document": CNPJ_A,
        "customer_name": "Cliente",
        "issue_date": date(2026, 1, 10),
        "due_date": date(2026, 2, 10),
        "original_amount": Decimal("100.00"),
        "open_balance": Decimal("100.00"),
        "status": ReceivableStatus.OPEN,
        "erp_status": "AB",
    }
    data.update(overrides)
    return FinancialTitle(**data)  # type: ignore[arg-type]


def test_title_key_roundtrip_and_validation() -> None:
    assert KEY.external_id == "1|1|DP|123"
    assert TitleKey.from_external_id(KEY.external_id) == KEY
    with pytest.raises(ValueError, match="inválido"):
        TitleKey("1", "", "DP", "1")
    with pytest.raises(ValueError, match="inválido"):
        TitleKey("1", "1", "D|P", "1")
    with pytest.raises(ValueError, match="inválido"):
        TitleKey.from_external_id("1|2")


def test_record_hash_is_stable_and_detects_changes() -> None:
    title = make_title()
    assert title.record_hash == make_title().record_hash
    assert title.record_hash != make_title(open_balance=Decimal("50.00")).record_hash
    assert title.record_hash != make_title(erp_status="LQ").record_hash


def test_valid_title_has_no_issues() -> None:
    assert validate_title(make_title()) == []


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"customer_document": "12345678000100"}, "invalid_cnpj"),
        (
            {"original_amount": Decimal("0.00"), "open_balance": Decimal("0.00")},
            "original_amount_not_positive",
        ),
        ({"open_balance": Decimal("-1.00")}, "open_balance_negative"),
        ({"open_balance": Decimal("100.01")}, "open_balance_exceeds_original"),
        ({"due_date": date(2026, 1, 1)}, "due_before_issue"),
        ({"open_balance": Decimal("1.005")}, "amount_precision"),
        ({"original_amount": Decimal("10000000000000.00")}, "amount_too_large"),
    ],
)
def test_validation_rules(overrides: dict[str, object], code: str) -> None:
    issues = validate_title(make_title(**overrides))
    assert code in {i.code for i in issues}
    assert all(i.title_key == KEY.external_id for i in issues)


def test_diff_financial_reports_before_and_after() -> None:
    stored = StoredTitle(
        receivable_id=__import__("uuid").uuid4(),
        key=KEY,
        original_amount=Decimal("100.00"),
        open_balance=Decimal("100.00"),
        status=ReceivableStatus.OPEN,
        erp_status="AB",
        record_hash="x",
    )
    paid = make_title(open_balance=Decimal("0.00"), erp_status="LQ", status=ReceivableStatus.PAID)
    change = diff_financial(stored, paid, ReceivableStatus.PAID)
    assert change is not None
    assert change.changed_fields == ("open_balance", "erp_status", "status")
    assert (change.previous_open_balance, change.new_open_balance) == (
        Decimal("100.00"),
        Decimal("0.00"),
    )
    same = replace(paid, open_balance=Decimal("100.00"), erp_status="AB")
    assert diff_financial(stored, same, ReceivableStatus.OPEN) is None


@pytest.mark.parametrize(
    ("current", "erp", "expected"),
    [
        (None, ReceivableStatus.OPEN, ReceivableStatus.OPEN),
        (ReceivableStatus.IN_BORDERO, ReceivableStatus.OPEN, ReceivableStatus.IN_BORDERO),
        (ReceivableStatus.ASSIGNED, ReceivableStatus.OPEN, ReceivableStatus.ASSIGNED),
        (ReceivableStatus.IN_BORDERO, ReceivableStatus.PAID, ReceivableStatus.PAID),
        (ReceivableStatus.OPEN, ReceivableStatus.CANCELLED, ReceivableStatus.CANCELLED),
        (ReceivableStatus.PAID, ReceivableStatus.OPEN, ReceivableStatus.OPEN),
    ],
)
def test_resolve_internal_status(
    current: ReceivableStatus | None, erp: ReceivableStatus, expected: ReceivableStatus
) -> None:
    assert resolve_internal_status(current, erp) is expected


def test_import_permissions() -> None:
    ensure_can_import(UserRole.ADMIN)
    ensure_can_import(UserRole.OPERATOR)
    for role in (UserRole.APPROVER, UserRole.VIEWER):
        with pytest.raises(PermissionDeniedError):
            ensure_can_import(role)
