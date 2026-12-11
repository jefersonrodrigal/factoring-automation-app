"""Exceções de infraestrutura da aplicação (não relacionadas a regras de negócio)."""


class FactoringAutomationError(Exception):
    """Raiz de todas as exceções lançadas pela aplicação."""


class ConfigurationError(FactoringAutomationError):
    """Configuração ausente ou inválida."""
