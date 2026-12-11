"""Obtenção da razão social do cliente.

A porta Exportar/ConsultarGeral de contas a receber não retorna a razão social:
ela deve vir do cadastro de clientes. A consulta ao serviço de clientes do Senior
será implementada após a confirmação da documentação da versão instalada; até lá,
o resolvedor é injetável (ex.: simulador, cache local).
"""

from __future__ import annotations

from typing import Protocol


class CustomerNameResolver(Protocol):
    """Fornece a razão social pelo código do cliente no ERP."""

    def resolve(self, company_code: str, customer_code: str) -> str | None:
        """Razão social, ou ``None`` se indisponível."""
        ...


class NullCustomerNameResolver:
    """Não resolve nomes: clientes já cadastrados localmente continuam funcionando."""

    def resolve(self, company_code: str, customer_code: str) -> str | None:
        """Sempre ``None``."""
        return None


class MappingCustomerNameResolver:
    """Resolvedor em memória (``(empresa, cliente) -> razão social``)."""

    def __init__(self, names: dict[tuple[str, str], str]) -> None:
        self._names = names

    def resolve(self, company_code: str, customer_code: str) -> str | None:
        """Razão social cadastrada no mapeamento."""
        return self._names.get((company_code, customer_code))
