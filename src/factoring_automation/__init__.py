"""Factoring Automation: automação de operações de factoring."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("factoring-automation")
except PackageNotFoundError:  # pragma: no cover - executado sem instalação
    __version__ = "0.0.0"

__all__ = ["__version__"]
