"""Normalização de valores de origem (texto de arquivo, célula Excel, XML Senior)."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

_DIGITS = re.compile(r"\D")
_THOUSANDS_DOT = re.compile(r"^-?\d{1,3}(\.\d{3})+$")
_DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y")
_DATETIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
)
CENT = Decimal("0.01")
_NBSP = chr(0xA0)


class NormalizationError(ValueError):
    """Valor de origem que não pode ser convertido."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def normalize_header(value: str) -> str:
    """Cabeçalho comparável: sem acentos, minúsculo, ``_`` no lugar de espaços."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^0-9a-zA-Z]+", "_", text.strip()).strip("_")
    return text.lower()


def is_blank(value: object) -> bool:
    """Vazio, ``None`` ou só espaços."""
    return value is None or (isinstance(value, str) and not value.strip())


def clean_text(value: object) -> str | None:
    """Texto aparado; números inteiros vindos de Excel (``12.0``) viram ``"12"``."""
    if is_blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value).strip()


def parse_code(value: object, field: str, required: bool = True) -> str | None:
    """Código identificador (empresa, filial, tipo, número): texto sem separadores ``|``."""
    text = clean_text(value)
    if text is None:
        if required:
            raise NormalizationError(field, f"Campo obrigatório vazio: {field}.")
        return None
    if "|" in text:
        raise NormalizationError(field, f"Caractere '|' não permitido em {field}.")
    return text


def parse_date(value: object, field: str) -> date:
    """Datas ``dd/mm/aaaa``, ISO, ``datetime`` (Excel/XML)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = clean_text(value)
    if text is None:
        raise NormalizationError(field, f"Data obrigatória vazia: {field}.")
    candidate = text[:10] if "T" in text else text
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    raise NormalizationError(field, f"Data inválida em {field}: {text!r}.")


def parse_datetime(value: object, field: str) -> datetime | None:
    """Data/hora opcional, interpretada como UTC quando não há fuso."""
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in _DATETIME_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return datetime.combine(parse_date(text, field), datetime.min.time(), tzinfo=UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _text_to_decimal(raw: object, text: str, field: str) -> Decimal:
    text = text.replace("R$", "").replace(" ", "").replace(_NBSP, "")
    if "," in text and "." in text:
        decimal_comma = text.rfind(",") > text.rfind(".")
        text = text.replace(".", "").replace(",", ".") if decimal_comma else text.replace(",", "")
    elif "," in text:
        if text.count(",") > 1:
            raise NormalizationError(field, f"Valor inválido em {field}: {raw!r}.")
        text = text.replace(",", ".")
    elif _THOUSANDS_DOT.match(text):
        if text.count(".") == 1:
            raise NormalizationError(
                field, f"Valor ambíguo em {field}: {raw!r} (use vírgula ou 2 casas decimais)."
            )
        text = text.replace(".", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise NormalizationError(field, f"Valor inválido em {field}: {raw!r}.") from None


def parse_money(value: object, field: str) -> Decimal:
    """Valor monetário em ``Decimal`` com 2 casas, sem nunca passar por ``float`` impreciso.

    Aceita ``1234.56`` (Senior Double/ISO), ``1234,56`` (Senior String), ``1.234,56``
    e ``1,234.56``. Valores ambíguos (ex.: ``1.234``) ou com mais de 2 casas são
    rejeitados em vez de arredondados.
    """
    if isinstance(value, bool):
        raise NormalizationError(field, f"Valor inválido em {field}: {value!r}.")
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, float):
        amount = Decimal(repr(value))
    else:
        text = clean_text(value)
        if text is None:
            raise NormalizationError(field, f"Valor obrigatório vazio: {field}.")
        amount = _text_to_decimal(value, text, field)
    if not amount.is_finite():
        raise NormalizationError(field, f"Valor inválido em {field}: {value!r}.")
    if amount != amount.quantize(CENT):
        raise NormalizationError(field, f"{field} com mais de 2 casas decimais: {value!r}.")
    return amount.quantize(CENT)


def parse_document(value: object, field: str) -> str:
    """Documento apenas com dígitos (a validação de CNPJ ocorre na camada de validação)."""
    text = clean_text(value)
    if text is None:
        raise NormalizationError(field, f"Documento obrigatório vazio: {field}.")
    digits = _DIGITS.sub("", text)
    if not digits:
        raise NormalizationError(field, f"Documento inválido em {field}: {text!r}.")
    # Excel costuma remover zeros à esquerda de CNPJs numéricos.
    return digits.zfill(14) if len(digits) < 14 else digits  # noqa: PLR2004
