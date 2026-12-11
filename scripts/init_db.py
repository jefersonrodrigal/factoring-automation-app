"""Cria/atualiza o banco (Alembic ``upgrade head``) e opcionalmente carrega dados fictícios.

Uso:
    uv run python scripts/init_db.py            # apenas migrations
    uv run python scripts/init_db.py --seed     # migrations + dados de demonstração
"""

from __future__ import annotations

import argparse
from pathlib import Path

from alembic import command
from alembic.config import Config

from factoring_automation.core.bootstrap import bootstrap
from factoring_automation.core.logger import get_logger
from factoring_automation.infrastructure.persistence import Database
from factoring_automation.infrastructure.persistence.database import build_database_url
from factoring_automation.infrastructure.persistence.seed import seed_demo_data
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

PROJECT_ROOT = Path(__file__).resolve().parent.parent
logger = get_logger("scripts.init_db")


def main() -> int:
    """Executa as migrations e, com ``--seed``, a carga de demonstração."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="carrega dados fictícios")
    args = parser.parse_args()

    context = bootstrap()
    database = Database.from_settings(context.settings)
    logger.info("Banco de dados: %s", database.safe_url)

    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_url"] = build_database_url(context.settings)
    config.attributes["skip_logging_config"] = True
    command.upgrade(config, "head")
    logger.info("Migrations aplicadas.")

    if args.seed:
        with SqlAlchemyUnitOfWork(database.session_factory) as uow:
            seed_demo_data(uow)
            uow.commit()

    database.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
