"""Testes do value object CNPJ."""

import pytest

from factoring_automation.domain.exceptions import InvalidCnpjError
from factoring_automation.domain.value_objects import is_valid_cnpj, normalize_cnpj


@pytest.mark.parametrize("value", ["11.222.333/0001-81", "11222333000181"])
def test_valid_cnpj_is_normalized(value: str) -> None:
    assert normalize_cnpj(value) == "11222333000181"


@pytest.mark.parametrize(
    "value", ["11.222.333/0001-82", "00000000000000", "1122233300018", "abc", ""]
)
def test_invalid_cnpj(value: str) -> None:
    assert not is_valid_cnpj(value)
    with pytest.raises(InvalidCnpjError):
        normalize_cnpj(value)
