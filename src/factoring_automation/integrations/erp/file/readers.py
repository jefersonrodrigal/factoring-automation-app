"""Leitura de linhas de CSV e Excel com mapeamento de cabeçalhos para campos canônicos."""

from __future__ import annotations

import csv
import io
from typing import TYPE_CHECKING

from openpyxl import load_workbook

from factoring_automation.domain.exceptions import InvalidImportFileError
from factoring_automation.integrations.erp.fields import FIELDS, REQUIRED_COLUMNS
from factoring_automation.integrations.erp.normalization import is_blank, normalize_header

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

Row = tuple[int, dict[str, object]]

_ENCODINGS = ("utf-8-sig", "cp1252")
_DELIMITERS = ";,\t"

# cabeçalho normalizado -> campo canônico
_HEADER_INDEX: dict[str, str] = {}
for _spec in FIELDS:
    for _name in (_spec.name, _spec.senior_name, *_spec.aliases):
        if _name:
            _HEADER_INDEX[normalize_header(_name)] = _spec.name


def map_headers(headers: Sequence[object]) -> dict[int, str]:
    """Posição da coluna -> campo canônico; valida obrigatórias e duplicadas.

    Raises:
        InvalidImportFileError: cabeçalho ausente, coluna duplicada ou obrigatória faltando.
    """
    mapping: dict[int, str] = {}
    seen: dict[str, object] = {}
    for position, header in enumerate(headers):
        if is_blank(header):
            continue
        canonical = _HEADER_INDEX.get(normalize_header(str(header)))
        if canonical is None:
            continue  # colunas extras são ignoradas
        if canonical in seen:
            raise InvalidImportFileError(
                f"Colunas duplicadas para o campo {canonical!r}: {seen[canonical]!r} e {header!r}."
            )
        seen[canonical] = header
        mapping[position] = canonical
    missing = [name for name in REQUIRED_COLUMNS if name not in seen]
    if missing:
        raise InvalidImportFileError(f"Colunas obrigatórias ausentes: {', '.join(missing)}.")
    return mapping


def _decode(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in _ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InvalidImportFileError("Codificação do CSV não suportada (use UTF-8).")


def read_csv(path: Path) -> Iterator[Row]:
    """Linhas do CSV (número da linha no arquivo, valores por campo canônico)."""
    text = _decode(path)
    first_line = text.splitlines()[0] if text else ""
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(
            first_line, delimiters=_DELIMITERS
        )
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        headers = next(reader)
    except StopIteration:
        raise InvalidImportFileError("CSV sem cabeçalho.") from None
    mapping = map_headers(headers)
    for row in reader:
        values: dict[str, object] = {
            field: (row[pos] if pos < len(row) else None) for pos, field in mapping.items()
        }
        yield reader.line_num, values


def read_xlsx(path: Path) -> Iterator[Row]:
    """Linhas da primeira planilha; o cabeçalho é a primeira linha não vazia."""
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise InvalidImportFileError(f"Planilha inválida ou corrompida: {exc}") from exc
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        mapping: dict[int, str] | None = None
        for line_number, row in enumerate(rows, start=1):
            if mapping is None:
                if all(is_blank(cell) for cell in row):
                    continue
                mapping = map_headers(row)
                continue
            values: dict[str, object] = {
                f: (row[pos] if pos < len(row) else None) for pos, f in mapping.items()
            }
            yield line_number, values
        if mapping is None:
            raise InvalidImportFileError("Planilha sem cabeçalho.")
    finally:
        workbook.close()
