"""Objetos de valor imutáveis (ex.: CNPJ, valor monetário, taxa)."""

from factoring_automation.domain.value_objects.cnpj import is_valid_cnpj, normalize_cnpj

__all__ = ["is_valid_cnpj", "normalize_cnpj"]
