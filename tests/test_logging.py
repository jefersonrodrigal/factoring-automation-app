"""Testes do sistema centralizado de logging."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from factoring_automation.core.logger import (
    LOG_FILE_NAME,
    ROOT_LOGGER_NAME,
    JsonFormatter,
    configure_logging,
    get_logger,
)

if TYPE_CHECKING:
    from factoring_automation.core.config import Settings


def test_get_logger_places_foreign_names_under_app_hierarchy() -> None:
    assert get_logger("__main__").name == f"{ROOT_LOGGER_NAME}.__main__"
    assert get_logger("factoring_automation.core").name == "factoring_automation.core"


def test_configure_logging_writes_to_rotating_file(settings: Settings) -> None:
    configure_logging(settings)

    get_logger("tests").info("mensagem de teste com acentuação")
    for handler in logging.getLogger(ROOT_LOGGER_NAME).handlers:
        handler.flush()

    content = (settings.log_dir / LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "mensagem de teste com acentuação" in content
    assert "INFO" in content


def test_file_handler_is_disabled_when_configured(settings: Settings) -> None:
    configure_logging(settings.model_copy(update={"log_to_file": False}))

    handlers = logging.getLogger(ROOT_LOGGER_NAME).handlers
    assert [type(h) for h in handlers] == [logging.StreamHandler]
    assert not settings.log_dir.exists()


def test_configure_logging_is_idempotent(settings: Settings) -> None:
    configure_logging(settings)
    configure_logging(settings)

    assert len(logging.getLogger(ROOT_LOGGER_NAME).handlers) == 2


def test_json_formatter_emits_valid_json_with_extras() -> None:
    record = logging.LogRecord(
        name="factoring_automation.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="título %s processado",
        args=("123",),
        exc_info=None,
    )
    record.operation_id = 42

    payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "título 123 processado"
    assert payload["level"] == "INFO"
    assert payload["extra"] == {"operation_id": 42}
