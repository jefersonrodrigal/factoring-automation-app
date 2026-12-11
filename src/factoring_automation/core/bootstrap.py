"""Inicialização da aplicação (composition root).

É o único ponto que conhece todas as camadas. Nas próximas etapas, aqui serão
instanciados repositórios, clientes de integração e casos de uso, injetando as
implementações concretas nas portas definidas no domínio.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from factoring_automation import __version__
from factoring_automation.core.config import Settings, load_settings
from factoring_automation.core.logger import configure_logging, get_logger

if TYPE_CHECKING:
    from pathlib import Path

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ApplicationContext:
    """Dependências compartilhadas, criadas uma única vez na inicialização."""

    settings: Settings


def bootstrap(
    settings: Settings | None = None,
    env_file: str | Path | None = ".env",
) -> ApplicationContext:
    """Carrega configurações, configura logging e prepara diretórios de trabalho.

    Args:
        settings: Configurações já construídas (útil em testes). Se ``None``,
            são carregadas do ambiente e de ``env_file``.
        env_file: Arquivo ``.env`` usado quando ``settings`` não é informado.
    """
    resolved = settings if settings is not None else load_settings(env_file)
    configure_logging(resolved)
    resolved.data_dir.mkdir(parents=True, exist_ok=True)

    logger.info(
        "Aplicação inicializada: %s v%s (ambiente=%s)",
        resolved.app_name,
        __version__,
        resolved.app_env.value,
    )
    logger.debug("Configurações efetivas: %s", resolved.model_dump(mode="json"))
    return ApplicationContext(settings=resolved)
