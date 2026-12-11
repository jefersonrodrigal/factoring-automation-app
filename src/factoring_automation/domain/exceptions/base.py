"""Exceção base do domínio.

Mantida independente de ``core`` para que o domínio não dependa de nenhuma
outra camada.
"""


class DomainError(Exception):
    """Raiz das exceções de regra de negócio."""


class InvalidCnpjError(DomainError, ValueError):
    """CNPJ com formato ou dígitos verificadores inválidos."""
