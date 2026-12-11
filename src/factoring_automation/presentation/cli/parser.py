"""Definição dos argumentos de linha de comando."""

from __future__ import annotations

import argparse

from factoring_automation import __version__


def build_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos da CLI."""
    parser = argparse.ArgumentParser(
        prog="factoring-automation",
        description="Automação de operações de factoring.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="apenas inicializa a aplicação (config + logging) e encerra",
    )
    parser.add_argument(
        "--env-file",
        default=".env",
        help="caminho do arquivo .env (padrão: .env)",
    )
    return parser
