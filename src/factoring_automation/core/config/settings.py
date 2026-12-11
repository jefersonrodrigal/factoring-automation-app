"""Definição e carregamento das configurações da aplicação.

As configurações são lidas, em ordem de prioridade, de:

1. variáveis de ambiente do processo;
2. arquivo ``.env`` no diretório de execução;
3. valores padrão definidos aqui.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from factoring_automation.core.exceptions import ConfigurationError

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

MAX_TCP_PORT = 65535


class Environment(StrEnum):
    """Ambientes de execução suportados."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"
    TEST = "test"


class LogFormat(StrEnum):
    """Formatos de saída do log."""

    TEXT = "text"
    JSON = "json"


class Settings(BaseSettings):
    """Configurações globais e imutáveis da aplicação."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = Field(default="factoring-automation", min_length=1)
    app_env: Environment = Environment.DEVELOPMENT
    app_debug: bool = False

    data_dir: Path = Path("data")

    log_level: LogLevel = "INFO"
    log_format: LogFormat = LogFormat.TEXT
    log_dir: Path = Path("logs")
    log_to_file: bool = True
    log_file_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    log_file_backup_count: int = Field(default=5, ge=0)

    # Conexão com o PostgreSQL, em partes. A URL é montada na infraestrutura
    # (com escape de caracteres especiais). SecretStr evita a senha em logs/dumps.
    db_user: str = Field(default="factoring", min_length=1)
    db_password: SecretStr = SecretStr("factoring")
    db_host: str = Field(default="localhost", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=MAX_TCP_PORT)
    database: str = Field(default="factoring_automation", min_length=1)
    database_echo: bool = False
    database_pool_size: int = Field(default=5, ge=1)
    database_max_overflow: int = Field(default=10, ge=0)
    database_pool_timeout: int = Field(default=30, ge=1)

    # --- Importação de títulos (Etapa 03) ---------------------------------------
    import_max_file_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    import_chunk_size: int = Field(default=500, ge=1, le=10_000)
    import_lock_ttl_seconds: int = Field(default=3600, ge=60)

    # --- Senior G5/G6 (web services SOAP, somente leitura) -----------------------
    senior_base_url: str | None = None
    senior_user: str | None = None
    senior_password: SecretStr | None = None
    senior_encryption: int = Field(default=0, ge=0)
    senior_system_id: str | None = Field(default=None, max_length=15)
    senior_soap_namespace: str = "http://services.senior.com.br"
    senior_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    senior_max_retries: int = Field(default=3, ge=0, le=10)
    senior_retry_backoff_seconds: float = Field(default=1.0, ge=0, le=60)
    senior_page_size: int = Field(default=100, ge=1, le=99_999)
    senior_confirm_batches: bool = False
    senior_verify_tls: bool = True

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _production_rules(self) -> Settings:
        """Produção exige TLS verificado na comunicação com o ERP."""
        if self.app_env is Environment.PRODUCTION:
            if self.senior_base_url and not self.senior_base_url.lower().startswith("https://"):
                raise ValueError("Em produção, SENIOR_BASE_URL deve usar https://.")
            if not self.senior_verify_tls:
                raise ValueError("Em produção, SENIOR_VERIFY_TLS não pode ser false.")
        return self

    @property
    def is_production(self) -> bool:
        """Indica se a aplicação está em ambiente de produção."""
        return self.app_env is Environment.PRODUCTION

    @property
    def effective_log_level(self) -> LogLevel:
        """Nível de log efetivo: ``APP_DEBUG=true`` força ``DEBUG``."""
        return "DEBUG" if self.app_debug else self.log_level


def load_settings(env_file: str | Path | None = ".env") -> Settings:
    """Carrega e valida as configurações, convertendo erros em ``ConfigurationError``.

    Args:
        env_file: Caminho do arquivo ``.env``; ``None`` ignora o arquivo.
    """
    try:
        return Settings(_env_file=env_file)
    except ValidationError as exc:
        raise ConfigurationError(f"Configuração inválida:\n{exc}") from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna a instância única (cacheada) das configurações."""
    return load_settings()
