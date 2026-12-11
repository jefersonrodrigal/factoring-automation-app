"""Dados fictícios de títulos para os testes da integração com ERP."""

from __future__ import annotations

import csv
from typing import TYPE_CHECKING

from openpyxl import Workbook

from factoring_automation.integrations.erp.senior.simulator import fake_cnpj

if TYPE_CHECKING:
    from pathlib import Path

HEADERS = [
    "codigo_empresa",
    "codigo_filial",
    "tipo_titulo",
    "numero_titulo",
    "situacao",
    "situacao_anterior",
    "data_emissao",
    "data_vencimento",
    "codigo_cliente",
    "cnpj_cliente",
    "razao_social",
    "valor_original",
    "saldo_aberto",
    "filial_nota_fiscal",
    "serie_nota_fiscal",
    "numero_nota_fiscal",
    "identificador_faturamento",
    "numero_parcela",
]
CNPJ_A = fake_cnpj("123456780001")
CNPJ_B = fake_cnpj("876543210001")


def row(number: str, **overrides: str) -> dict[str, str]:
    """Linha válida (título do cliente A); ``overrides`` altera campos."""
    data = {
        "codigo_empresa": "1",
        "codigo_filial": "1",
        "tipo_titulo": "DP",
        "numero_titulo": number,
        "situacao": "AB",
        "situacao_anterior": "",
        "data_emissao": "10/01/2026",
        "data_vencimento": "10/02/2026",
        "codigo_cliente": "100",
        "cnpj_cliente": CNPJ_A,
        "razao_social": "Cliente Fictício A Ltda.",
        "valor_original": "1.500,00",
        "saldo_aberto": "1.500,00",
        "filial_nota_fiscal": "1",
        "serie_nota_fiscal": "1",
        "numero_nota_fiscal": "9001",
        "identificador_faturamento": "",
        "numero_parcela": "1",
    }
    data.update(overrides)
    return data


def write_csv(
    path: Path,
    rows: list[dict[str, str]],
    *,
    headers: list[str] | None = None,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Path:
    """Grava um CSV de teste."""
    columns = headers or HEADERS
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(columns)
        for item in rows:
            writer.writerow([item.get(c, "") for c in columns])
    return path


def write_xlsx(path: Path, rows: list[list[object]], headers: list[str] | None = None) -> Path:
    """Grava uma planilha de teste."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(headers or HEADERS)
    for values in rows:
        sheet.append(values)
    workbook.save(path)
    return path
