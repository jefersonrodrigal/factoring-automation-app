"""Sistema centralizado de logging.

Uso:

    from factoring_automation.core.logger import get_logger

    logger = get_logger(__name__)
    logger.info("Operação iniciada", extra={"operation_id": 42})

``configure_logging`` deve ser chamado uma única vez, no bootstrap da aplicação.
Os módulos apenas obtêm loggers com ``get_logger``; nunca configuram handlers.
"""

from __future__ import annotations

import json
import logging
import logging.config
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, override

from factoring_automation.core.config import LogFormat

if TYPE_CHECKING:
    from pathlib import Path

    from factoring_automation.core.config import Settings

ROOT_LOGGER_NAME = "factoring_automation"
LOG_FILE_NAME = "factoring_automation.log"
TEXT_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Atributos padrão de ``LogRecord``; o que não estiver aqui veio de ``extra=``.
_RESERVED_RECORD_ATTRS = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys() | {"message", "asctime"}
)


class JsonFormatter(logging.Formatter):
    """Formata cada registro como uma linha JSON (adequado a agregadores de log)."""

    @override
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "line": record.lineno,
        }
        extras = {
            key: value
            for key, value in vars(record).items()
            if key not in _RESERVED_RECORD_ATTRS and not key.startswith("_")
        }
        if extras:
            payload["extra"] = extras
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def build_logging_config(settings: Settings) -> dict[str, Any]:
    """Monta o dicionário de configuração para ``logging.config.dictConfig``."""
    formatter = "json" if settings.log_format is LogFormat.JSON else "text"
    level = settings.effective_log_level

    handlers: dict[str, dict[str, Any]] = {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": formatter,
            "stream": "ext://sys.stderr",
        },
    }
    if settings.log_to_file:
        log_file: Path = settings.log_dir / LOG_FILE_NAME
        handlers["file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": formatter,
            "filename": str(log_file),
            "maxBytes": settings.log_file_max_bytes,
            "backupCount": settings.log_file_backup_count,
            "encoding": "utf-8",
        }

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "text": {"format": TEXT_FORMAT, "datefmt": DATE_FORMAT},
            "json": {"()": JsonFormatter},
        },
        "handlers": handlers,
        "loggers": {
            ROOT_LOGGER_NAME: {
                "level": level,
                "handlers": list(handlers),
                "propagate": False,
            },
        },
        # Bibliotecas de terceiros só emitem WARNING ou superior.
        "root": {"level": "WARNING", "handlers": ["console"]},
    }


def configure_logging(settings: Settings) -> None:
    """Aplica a configuração de logging. Idempotente: pode ser chamada novamente."""
    if settings.log_to_file:
        settings.log_dir.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(build_logging_config(settings))
    logging.captureWarnings(capture=True)


def get_logger(name: str) -> logging.Logger:
    """Retorna um logger dentro da hierarquia da aplicação.

    Nomes fora do pacote (ex.: ``"__main__"``) são prefixados para herdar a
    configuração do logger raiz da aplicação.
    """
    if name == ROOT_LOGGER_NAME or name.startswith(f"{ROOT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")
