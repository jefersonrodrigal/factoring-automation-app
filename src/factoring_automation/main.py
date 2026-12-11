"""Ponto de entrada da aplicação.

Execução:

    uv run factoring-automation            # script instalado pelo pyproject
    uv run python -m factoring_automation  # módulo
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from factoring_automation.core.bootstrap import bootstrap
from factoring_automation.core.exceptions import ConfigurationError
from factoring_automation.core.logger import get_logger
from factoring_automation.presentation.cli.parser import build_parser

if TYPE_CHECKING:
    from collections.abc import Sequence

EXIT_OK = 0
EXIT_CONFIG_ERROR = 2
EXIT_UNEXPECTED_ERROR = 1

logger = get_logger(__name__)


def main(argv: Sequence[str] | None = None) -> int:
    """Inicializa a aplicação e retorna o código de saída do processo."""
    args = build_parser().parse_args(argv)

    try:
        context = bootstrap(env_file=args.env_file)
    except ConfigurationError as exc:
        # O logging ainda não está configurado: reporta direto no stderr.
        print(f"[ERRO] {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    try:
        if args.check:
            logger.info("Verificação de inicialização concluída com sucesso.")
            return EXIT_OK

        # Os fluxos de negócio serão registrados aqui nas próximas etapas.
        logger.info("Nenhum fluxo de negócio registrado ainda (%s).", context.settings.app_name)
        return EXIT_OK
    except Exception:
        logger.exception("Erro inesperado durante a execução.")
        return EXIT_UNEXPECTED_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
