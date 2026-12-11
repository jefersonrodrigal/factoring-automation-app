"""Montagem do conector Senior a partir das configurações (por ambiente)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from factoring_automation.core.exceptions import ConfigurationError
from factoring_automation.integrations.erp.senior.config import SeniorSoapConfig

if TYPE_CHECKING:
    from factoring_automation.core.config import Settings

_REQUIRED = {
    "senior_base_url": "SENIOR_BASE_URL",
    "senior_user": "SENIOR_USER",
    "senior_password": "SENIOR_PASSWORD",
    "senior_system_id": "SENIOR_SYSTEM_ID",
}


def senior_config_from_settings(settings: Settings) -> SeniorSoapConfig:
    """Cria a configuração SOAP; credenciais vêm exclusivamente do ambiente/.env.

    Raises:
        ConfigurationError: variáveis obrigatórias ausentes.
    """
    missing = [env for attr, env in _REQUIRED.items() if not getattr(settings, attr)]
    if missing:
        raise ConfigurationError(f"Integração Senior não configurada: defina {', '.join(missing)}.")
    assert settings.senior_password is not None  # garantido acima
    return SeniorSoapConfig(
        base_url=str(settings.senior_base_url),
        user=str(settings.senior_user),
        password=settings.senior_password.get_secret_value(),
        system_id=str(settings.senior_system_id),
        encryption=settings.senior_encryption,
        namespace=settings.senior_soap_namespace,
        timeout_seconds=settings.senior_timeout_seconds,
        max_retries=settings.senior_max_retries,
        retry_backoff_seconds=settings.senior_retry_backoff_seconds,
        page_size=settings.senior_page_size,
        confirm_batches=settings.senior_confirm_batches,
        verify_tls=settings.senior_verify_tls,
    )


def ensure_simulator_allowed(settings: Settings) -> None:
    """O simulador nunca pode ser usado em produção."""
    if settings.is_production:
        raise ConfigurationError("O simulador Senior não pode ser usado em produção.")
