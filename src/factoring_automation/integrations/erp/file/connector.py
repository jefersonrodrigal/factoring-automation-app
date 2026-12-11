"""Conector de arquivo (CSV/Excel) — implementa ``ErpConnector``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from factoring_automation.domain.finance import RecordLocation
from factoring_automation.domain.finance.import_run import ImportSource, SourceType
from factoring_automation.integrations.erp.file.readers import read_csv, read_xlsx
from factoring_automation.integrations.erp.file.validation import validate_file
from factoring_automation.integrations.erp.record import build_record

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from factoring_automation.domain.finance import ParsedRecord

FILE_SCOPE = "file"


class FileErpConnector:
    """Lê títulos de um arquivo exportado do ERP.

    O arquivo é validado (extensão, tamanho, conteúdo) e tem o SHA-256 calculado na
    construção; cabeçalhos são validados no início da leitura.
    """

    def __init__(self, path: Path, *, max_bytes: int) -> None:
        self._file = validate_file(path, max_bytes=max_bytes)

    @property
    def source(self) -> ImportSource:
        """Origem: nome do arquivo, hash e tamanho."""
        return ImportSource(
            source_type=self._file.source_type,
            name=self._file.path.name,
            scope=FILE_SCOPE,
            sha256=self._file.sha256,
            size_bytes=self._file.size_bytes,
        )

    def iter_records(self, checkpoint: str | None = None) -> Iterator[ParsedRecord]:
        """Registros normalizados, um por linha de dados."""
        reader = read_xlsx if self._file.source_type is SourceType.XLSX else read_csv
        for line_number, values in reader(self._file.path):
            yield build_record(values, RecordLocation(line_number=line_number))

    def next_checkpoint(self) -> str | None:
        """Arquivos não usam checkpoint (o controle é pelo hash)."""
        return None

    def acknowledge(self) -> None:
        """Nada a confirmar para arquivos."""
