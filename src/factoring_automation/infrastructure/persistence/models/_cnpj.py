"""Validação de CNPJ compartilhada pelos modelos (usada com ``@validates``)."""

from factoring_automation.domain.value_objects import normalize_cnpj


def validate_cnpj(_instance: object, _key: str, value: str) -> str:
    """Normaliza para 14 dígitos; lança ``InvalidCnpjError`` se inválido."""
    return normalize_cnpj(value)
