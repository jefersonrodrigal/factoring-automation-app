"""Testes de carregamento e validação das configurações."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from factoring_automation.core.config import Environment, LogFormat, load_settings
from factoring_automation.core.exceptions import ConfigurationError

if TYPE_CHECKING:
    from pathlib import Path


def test_defaults_are_loaded_without_env_file() -> None:
    settings = load_settings(env_file=None)

    assert settings.app_name == "factoring-automation"
    assert settings.app_env is Environment.DEVELOPMENT
    assert settings.log_level == "INFO"
    assert settings.log_format is LogFormat.TEXT
    assert not settings.is_production


def test_environment_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("LOG_FORMAT", "json")

    settings = load_settings(env_file=None)

    assert settings.is_production
    assert settings.log_level == "WARNING"
    assert settings.log_format is LogFormat.JSON


def test_env_file_is_read(tmp_path: Path) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text("APP_NAME=teste-env\nLOG_LEVEL=ERROR\n", encoding="utf-8")

    settings = load_settings(env_file=env_file)

    assert settings.app_name == "teste-env"
    assert settings.log_level == "ERROR"


def test_database_settings_defaults_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = load_settings(env_file=None)
    assert (defaults.db_user, defaults.db_host, defaults.db_port, defaults.database) == (
        "factoring",
        "localhost",
        5432,
        "factoring_automation",
    )

    monkeypatch.setenv("DB_HOST", "10.0.0.5")
    monkeypatch.setenv("DB_PORT", "5433")
    monkeypatch.setenv("DB_PASSWORD", "segredo")
    settings = load_settings(env_file=None)

    assert settings.db_host == "10.0.0.5"
    assert settings.db_port == 5433
    assert settings.db_password.get_secret_value() == "segredo"
    assert "segredo" not in repr(settings)


def test_debug_forces_debug_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DEBUG", "true")

    assert load_settings(env_file=None).effective_log_level == "DEBUG"


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LOG_LEVEL", "VERBOSE"),
        ("APP_ENV", "homolog"),
        ("LOG_FILE_MAX_BYTES", "0"),
        ("DB_PORT", "porta"),
        ("DB_PORT", "70000"),
        ("DB_HOST", ""),
    ],
)
def test_invalid_values_raise_configuration_error(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(ConfigurationError):
        load_settings(env_file=None)
