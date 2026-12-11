"""Conector de arquivos: validação de arquivo, cabeçalhos e leitura CSV/Excel."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from factoring_automation.domain.exceptions import InvalidImportFileError
from factoring_automation.domain.finance.import_run import SourceType
from factoring_automation.integrations.erp.file import FileErpConnector
from tests.erp_samples import CNPJ_A, HEADERS, row, write_csv, write_xlsx

if TYPE_CHECKING:
    from pathlib import Path

MAX = 1024 * 1024


def test_csv_semicolon_with_accents(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "t.csv", [row("1"), row("2", razao_social="Ação Ç Ltda.")])
    connector = FileErpConnector(path, max_bytes=MAX)

    records = list(connector.iter_records())

    assert connector.source.source_type is SourceType.CSV
    assert connector.source.sha256 is not None
    assert len(connector.source.sha256) == 64
    assert [r.location.line_number for r in records] == [2, 3]
    assert all(r.is_valid for r in records)
    assert records[1].title is not None
    assert records[1].title.customer_name == "Ação Ç Ltda."


@pytest.mark.parametrize(
    ("delimiter", "encoding"), [(",", "utf-8"), ("\t", "utf-8"), (";", "cp1252")]
)
def test_csv_delimiters_and_encodings(tmp_path: Path, delimiter: str, encoding: str) -> None:
    path = write_csv(
        tmp_path / "t.csv",
        [row("1", razao_social="Pão de Açúcar", valor_original="10.00", saldo_aberto="5.00")],
        delimiter=delimiter,
        encoding=encoding,
    )
    (record,) = FileErpConnector(path, max_bytes=MAX).iter_records()
    assert record.is_valid
    assert record.title is not None
    assert record.title.customer_name == "Pão de Açúcar"
    assert record.title.open_balance == Decimal("5.00")


def test_senior_field_names_are_accepted_as_headers(tmp_path: Path) -> None:
    senior_headers = {
        "codigo_empresa": "codEmp",
        "codigo_filial": "codFil",
        "tipo_titulo": "codTpt",
        "numero_titulo": "numTit",
        "situacao": "sitTit",
        "data_emissao": "datEmi",
        "data_vencimento": "vctOri",
        "cnpj_cliente": "docIdeSac",
        "valor_original": "vlrOri",
        "saldo_aberto": "vlrAbe",
        "numero_nota_fiscal": "numNfv",
    }
    headers = [senior_headers.get(h, h) for h in HEADERS]
    data = {senior_headers.get(k, k): v for k, v in row("9").items()}
    path = write_csv(tmp_path / "s.csv", [data], headers=headers)
    (record,) = FileErpConnector(path, max_bytes=MAX).iter_records()
    assert record.is_valid


def test_xlsx_with_native_types(tmp_path: Path) -> None:
    values: list[object] = [row("1")[h] for h in HEADERS]
    values[HEADERS.index("data_emissao")] = datetime(2026, 1, 10)
    values[HEADERS.index("data_vencimento")] = datetime(2026, 2, 10)
    values[HEADERS.index("valor_original")] = 1500.5
    values[HEADERS.index("saldo_aberto")] = 1500.5
    values[HEADERS.index("codigo_empresa")] = 1.0
    values[HEADERS.index("cnpj_cliente")] = int(CNPJ_A)
    path = write_xlsx(tmp_path / "t.xlsx", [values, [None for _ in HEADERS]])
    connector = FileErpConnector(path, max_bytes=MAX)

    records = list(connector.iter_records())

    assert connector.source.source_type is SourceType.XLSX
    assert records[0].is_valid, records[0].issues
    assert records[0].title is not None
    assert records[0].title.original_amount == Decimal("1500.50")
    assert records[0].title.key.company_code == "1"
    assert records[1].is_blank


def test_blank_lines_are_identified(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "t.csv", [row("1"), {}, row("2")])
    records = list(FileErpConnector(path, max_bytes=MAX).iter_records())
    assert [r.is_blank for r in records] == [False, True, False]


@pytest.mark.parametrize("name", ["t.txt", "t.xls", "t.csv.exe"])
def test_rejects_extension(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_text("a;b\n1;2\n", encoding="utf-8")
    with pytest.raises(InvalidImportFileError, match="Extensão"):
        FileErpConnector(path, max_bytes=MAX)


def test_rejects_size_empty_and_missing(tmp_path: Path) -> None:
    big = write_csv(tmp_path / "big.csv", [row(str(n)) for n in range(50)])
    with pytest.raises(InvalidImportFileError, match="excede"):
        FileErpConnector(big, max_bytes=100)
    empty = tmp_path / "empty.csv"
    empty.write_bytes(b"")
    with pytest.raises(InvalidImportFileError, match="vazio"):
        FileErpConnector(empty, max_bytes=MAX)
    with pytest.raises(InvalidImportFileError, match="não encontrado"):
        FileErpConnector(tmp_path / "nao_existe.csv", max_bytes=MAX)


def test_rejects_content_mismatch(tmp_path: Path) -> None:
    fake_xlsx = tmp_path / "fake.xlsx"
    fake_xlsx.write_text("codigo;valor\n", encoding="utf-8")
    with pytest.raises(InvalidImportFileError, match="planilha"):
        FileErpConnector(fake_xlsx, max_bytes=MAX)
    binary_csv = tmp_path / "bin.csv"
    binary_csv.write_bytes(b"abc\x00def")
    with pytest.raises(InvalidImportFileError, match="binário"):
        FileErpConnector(binary_csv, max_bytes=MAX)
    corrupt = tmp_path / "corrupt.xlsx"
    corrupt.write_bytes(b"PK\x03\x04" + b"lixo" * 10)
    with pytest.raises(InvalidImportFileError, match="corrompida"):
        list(FileErpConnector(corrupt, max_bytes=MAX).iter_records())


def test_rejects_missing_required_columns(tmp_path: Path) -> None:
    headers = [h for h in HEADERS if h not in {"cnpj_cliente", "saldo_aberto"}]
    path = write_csv(tmp_path / "t.csv", [row("1")], headers=headers)
    with pytest.raises(InvalidImportFileError, match="cnpj_cliente, saldo_aberto"):
        list(FileErpConnector(path, max_bytes=MAX).iter_records())


def test_rejects_duplicated_columns(tmp_path: Path) -> None:
    headers = [*HEADERS, "vlrOri"]
    path = write_csv(tmp_path / "t.csv", [row("1")], headers=headers)
    with pytest.raises(InvalidImportFileError, match="duplicadas"):
        list(FileErpConnector(path, max_bytes=MAX).iter_records())


def test_row_errors_are_individualized(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "t.csv",
        [row("1"), row("2", cnpj_cliente="11.111.111/1111-11"), row("3", data_vencimento="xx")],
    )
    records = list(FileErpConnector(path, max_bytes=MAX).iter_records())
    assert [r.is_valid for r in records] == [True, False, False]
    assert records[1].issues[0].code == "invalid_cnpj"
    assert records[1].issues[0].location.line_number == 3
    assert records[2].issues[0].field_name == "data_vencimento"
