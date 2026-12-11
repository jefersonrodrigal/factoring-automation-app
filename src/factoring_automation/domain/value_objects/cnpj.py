"""CNPJ: normalização e validação dos dígitos verificadores."""

from __future__ import annotations

import re

from factoring_automation.domain.exceptions import InvalidCnpjError

CNPJ_LENGTH = 14
_NON_DIGITS = re.compile(r"\D")
_WEIGHTS_FIRST = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_WEIGHTS_SECOND = (6, *_WEIGHTS_FIRST)


def _check_digit(digits: str, weights: tuple[int, ...]) -> str:
    remainder = sum(int(d) * w for d, w in zip(digits, weights, strict=True)) % 11
    return "0" if remainder < 2 else str(11 - remainder)  # noqa: PLR2004


def compute_check_digits(base: str) -> str:
    """Calcula os dois dígitos verificadores para os 12 primeiros dígitos."""
    first = _check_digit(base, _WEIGHTS_FIRST)
    return first + _check_digit(base + first, _WEIGHTS_SECOND)


def is_valid_cnpj(value: str) -> bool:
    """Indica se ``value`` (com ou sem máscara) é um CNPJ válido."""
    digits = _NON_DIGITS.sub("", value)
    if len(digits) != CNPJ_LENGTH or len(set(digits)) == 1:
        return False
    return digits[12:] == compute_check_digits(digits[:12])


def normalize_cnpj(value: str) -> str:
    """Remove a máscara e valida; retorna os 14 dígitos.

    Raises:
        InvalidCnpjError: se o CNPJ for inválido.
    """
    digits = _NON_DIGITS.sub("", value)
    if not is_valid_cnpj(digits):
        raise InvalidCnpjError(f"CNPJ inválido: {value!r}")
    return digits
