"""Normalização de valores, datas, documentos, situações e registros."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from factoring_automation.domain.enums import ReceivableStatus
from factoring_automation.domain.finance import IssueSeverity, RecordLocation
from factoring_automation.integrations.erp.normalization import (
    NormalizationError,
    normalize_header,
    parse_date,
    parse_datetime,
    parse_document,
    parse_money,
)
from factoring_automation.integrations.erp.record import build_record
from factoring_automation.integrations.erp.senior.status import (
    SENIOR_SITUATIONS,
    classify_situation,
)
from tests.erp_samples import row


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.234,56", "1234.56"),
        ("1234,56", "1234.56"),
        ("1234.56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1.234.567,8", "1234567.80"),
        ("R$ 10,00", "10.00"),
        ("350,2", "350.20"),
        (12.5, "12.50"),
        (7, "7.00"),
        (Decimal("0.1"), "0.10"),
        ("-5,00", "-5.00"),
    ],
)
def test_parse_money(raw: object, expected: str) -> None:
    assert parse_money(raw, "v") == Decimal(expected)


@pytest.mark.parametrize(
    "raw", ["1.234", "1,2,3", "abc", "", None, "1,005", "NaN", True, 0.1 + 0.2]
)
def test_parse_money_rejects_invalid_or_ambiguous(raw: object) -> None:
    with pytest.raises(NormalizationError):
        parse_money(raw, "v")


@pytest.mark.parametrize(
    "raw",
    [
        "15/01/2026",
        "2026-01-15",
        "15-01-2026",
        "15.01.2026",
        "2026-01-15T00:00:00",
        datetime(2026, 1, 15, 10, 0),
        date(2026, 1, 15),
    ],
)
def test_parse_date(raw: object) -> None:
    assert parse_date(raw, "d") == date(2026, 1, 15)


@pytest.mark.parametrize("raw", ["31/02/2026", "2026/13/01", "ontem", "", None])
def test_parse_date_invalid(raw: object) -> None:
    with pytest.raises(NormalizationError):
        parse_date(raw, "d")


def test_parse_datetime_assumes_utc() -> None:
    assert parse_datetime("2026-01-15 10:30:00", "d") == datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
    assert parse_datetime(None, "d") is None


def test_parse_document_restores_leading_zeros() -> None:
    assert parse_document("11.222.333/0001-81", "c") == "11222333000181"
    assert parse_document(1222333000181, "c") == "01222333000181"
    with pytest.raises(NormalizationError):
        parse_document("---", "c")


def test_normalize_header() -> None:
    assert normalize_header("  Razão Social ") == "razao_social"
    assert normalize_header("codEmp") == "codemp"


def test_senior_situations_classification() -> None:
    assert classify_situation("AB") is ReceivableStatus.OPEN
    assert classify_situation("lq") is ReceivableStatus.PAID
    assert classify_situation("CA") is ReceivableStatus.CANCELLED
    assert classify_situation("ZZ") is None
    paid = {c for c in SENIOR_SITUATIONS if classify_situation(c) is ReceivableStatus.PAID}
    assert paid == {"LQ", "LC", "LI", "LM", "LO", "LP", "LS", "LV", "LX"}


def test_build_record_valid_preserves_identifiers() -> None:
    record = build_record(row("A1"), RecordLocation(line_number=2))
    assert record.is_valid
    assert record.title is not None
    title = record.title
    assert title.key.external_id == "1|1|DP|A1"
    assert title.original_amount == Decimal("1500.00")
    assert title.source_identifiers["numTit"] == "A1"
    assert title.billing_reference == {"filNfv": "1", "codSnf": "1", "numNfv": "9001"}
    assert title.installment_number == "1"


def test_build_record_explicit_billing_identifier() -> None:
    record = build_record(row("A1", identificador_faturamento="FAT-77"), RecordLocation())
    assert record.title is not None
    assert record.title.billing_reference == {"identificador": "FAT-77"}


def test_build_record_collects_all_errors_with_location() -> None:
    record = build_record(
        row("A1", data_emissao="99/99/2026", valor_original="abc", situacao="ZZ"),
        RecordLocation(line_number=7),
    )
    assert not record.is_valid
    codes = {(i.code, i.field_name) for i in record.issues}
    assert ("invalid_value", "data_emissao") in codes
    assert ("invalid_value", "valor_original") in codes
    assert ("unknown_status", "situacao") in codes
    assert all(i.location.line_number == 7 for i in record.issues)
    assert all(i.title_key == "1|1|DP|A1" for i in record.issues)


def test_build_record_blank_and_excluded() -> None:
    assert build_record({"a": "", "b": None}, RecordLocation()).is_blank
    excluded = build_record(row("A1", excluido="S"), RecordLocation())
    assert excluded.is_valid
    assert excluded.title is not None
    assert excluded.title.status is ReceivableStatus.CANCELLED
    assert excluded.issues[0].severity is IssueSeverity.WARNING
