"""Testes básicos de inicialização da aplicação."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from factoring_automation import __version__
from factoring_automation.core.bootstrap import bootstrap
from factoring_automation.main import EXIT_CONFIG_ERROR, EXIT_OK, main

if TYPE_CHECKING:
    from pathlib import Path

    from factoring_automation.core.config import Settings


def test_bootstrap_creates_working_directories(settings: Settings) -> None:
    context = bootstrap(settings=settings)

    assert context.settings is settings
    assert settings.data_dir.is_dir()
    assert settings.log_dir.is_dir()


def test_main_check_returns_success(tmp_path: Path) -> None:
    assert main(["--check"]) == EXIT_OK
    assert (tmp_path / "logs").is_dir()


def test_main_returns_config_error_for_invalid_env(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "INVALIDO")

    assert main(["--check"]) == EXIT_CONFIG_ERROR
    assert "Configuração inválida" in capsys.readouterr().err


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_module_execution_runs_as_subprocess(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "factoring_automation", "--check"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env={**os.environ, "LOG_TO_FILE": "false", "PYTHONUTF8": "1"},
    )

    assert result.returncode == EXIT_OK, result.stderr
    assert "Aplicação inicializada" in result.stderr
