"""Fixtures compartilhadas pelos testes."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from factoring_automation.core.config import Settings
from factoring_automation.core.config.settings import get_settings
from factoring_automation.core.logger import ROOT_LOGGER_NAME

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_APP_ENV_VARS = (
    "APP_NAME",
    "APP_ENV",
    "APP_DEBUG",
    "DATA_DIR",
    "LOG_LEVEL",
    "LOG_FORMAT",
    "LOG_DIR",
    "LOG_TO_FILE",
    "LOG_FILE_MAX_BYTES",
    "LOG_FILE_BACKUP_COUNT",
    "DB_USER",
    "DB_PASSWORD",
    "DB_HOST",
    "DB_PORT",
    "DATABASE",
    "DATABASE_ECHO",
    "DATABASE_POOL_SIZE",
    "DATABASE_MAX_OVERFLOW",
    "DATABASE_POOL_TIMEOUT",
    "IMPORT_MAX_FILE_BYTES",
    "IMPORT_CHUNK_SIZE",
    "IMPORT_LOCK_TTL_SECONDS",
    "SENIOR_BASE_URL",
    "SENIOR_USER",
    "SENIOR_PASSWORD",
    "SENIOR_ENCRYPTION",
    "SENIOR_SYSTEM_ID",
    "SENIOR_SOAP_NAMESPACE",
    "SENIOR_TIMEOUT_SECONDS",
    "SENIOR_MAX_RETRIES",
    "SENIOR_RETRY_BACKOFF_SECONDS",
    "SENIOR_PAGE_SIZE",
    "SENIOR_CONFIRM_BATCHES",
    "SENIOR_VERIFY_TLS",
)


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Isola cada teste de variáveis de ambiente, ``.env`` local e logging global."""
    for name in _APP_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()

    yield

    get_settings.cache_clear()
    for logger in (logging.getLogger(ROOT_LOGGER_NAME), logging.getLogger()):
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Configurações de teste gravando logs e dados em diretório temporário."""
    return Settings(
        _env_file=None,
        app_env="test",  # type: ignore[arg-type]
        log_dir=tmp_path / "logs",
        data_dir=tmp_path / "data",
    )
