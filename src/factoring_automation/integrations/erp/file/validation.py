"""Validação do arquivo antes da leitura: extensão, tamanho, conteúdo e hash."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from factoring_automation.domain.exceptions import InvalidImportFileError
from factoring_automation.domain.finance.import_run import SourceType

if TYPE_CHECKING:
    from pathlib import Path

ALLOWED_EXTENSIONS = {".csv": SourceType.CSV, ".xlsx": SourceType.XLSX}
_ZIP_SIGNATURE = b"PK\x03\x04"
_CHUNK = 1024 * 1024


@dataclass(frozen=True, slots=True)
class ValidatedFile:
    """Arquivo aprovado para leitura."""

    path: Path
    source_type: SourceType
    size_bytes: int
    sha256: str


def validate_file(path: Path, *, max_bytes: int) -> ValidatedFile:
    """Valida o arquivo e calcula o SHA-256.

    Raises:
        InvalidImportFileError: inexistente, extensão não permitida, vazio, acima do
            limite ou conteúdo incompatível com a extensão.
    """
    if not path.is_file():
        raise InvalidImportFileError(f"Arquivo não encontrado: {path.name}")
    source_type = ALLOWED_EXTENSIONS.get(path.suffix.lower())
    if source_type is None:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise InvalidImportFileError(
            f"Extensão não permitida: {path.suffix!r} (aceitas: {allowed})."
        )
    size = path.stat().st_size
    if size == 0:
        raise InvalidImportFileError("Arquivo vazio.")
    if size > max_bytes:
        raise InvalidImportFileError(
            f"Arquivo com {size} bytes excede o limite de {max_bytes} bytes."
        )

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        head = handle.read(_CHUNK)
        digest.update(head)
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)

    if source_type is SourceType.XLSX and not head.startswith(_ZIP_SIGNATURE):
        raise InvalidImportFileError("Conteúdo não corresponde a uma planilha .xlsx.")
    if source_type is SourceType.CSV and (b"\x00" in head or head.startswith(_ZIP_SIGNATURE)):
        raise InvalidImportFileError("Conteúdo binário não corresponde a um arquivo CSV.")
    return ValidatedFile(path, source_type, size, digest.hexdigest())
