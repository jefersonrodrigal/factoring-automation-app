"""Ambiente de execução do Alembic.

Ordem de resolução da URL do banco:

1. ``config.attributes["database_url"]`` (uso programático, ex.: testes);
2. ``-x url=...`` na linha de comando;
3. ``DB_USER``, ``DB_PASSWORD``, ``DB_HOST``, ``DB_PORT`` e ``DATABASE`` das
   configurações da aplicação (.env / ambiente).
"""

from __future__ import annotations

from logging.config import fileConfig
from typing import TYPE_CHECKING

from alembic import context

import factoring_automation.infrastructure.persistence.models  # noqa: F401 - registra as tabelas
from factoring_automation.core.config import load_settings
from factoring_automation.infrastructure.persistence import Base, create_db_engine
from factoring_automation.infrastructure.persistence.database import build_database_url
from factoring_automation.infrastructure.persistence.types import UtcDateTime

if TYPE_CHECKING:
    from typing import Any, Literal

    from alembic.autogenerate.api import AutogenContext
    from sqlalchemy import URL, Connection

config = context.config

if config.config_file_name is not None and not config.attributes.get("skip_logging_config"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str | URL:
    explicit: str | URL | None = config.attributes.get("database_url")
    if explicit:
        return explicit
    cli_url = context.get_x_argument(as_dictionary=True).get("url")
    if cli_url:
        return cli_url
    return build_database_url(load_settings())


def _render_item(type_: str, obj: Any, autogen_context: AutogenContext) -> str | Literal[False]:
    """Renderiza tipos customizados como tipos SQLAlchemy puros.

    Assim as migrations não importam código da aplicação e continuam válidas
    mesmo que os modelos mudem no futuro.
    """
    if type_ == "type" and isinstance(obj, UtcDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def _configure(connection: Connection | None = None, url: str | None = None) -> None:
    dialect = connection.dialect.name if connection is not None else (url or "").split(":")[0]
    context.configure(
        connection=connection,
        url=url,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        render_item=_render_item,
        # SQLite não suporta ALTER TABLE completo: usa "batch" (recria a tabela).
        render_as_batch=dialect.startswith("sqlite"),
        literal_binds=connection is None,
        dialect_opts={"paramstyle": "named"} if connection is None else {},
    )


def run_migrations_offline() -> None:
    """Gera o SQL sem conectar (``alembic upgrade head --sql``)."""
    url = _database_url()
    _configure(url=url if isinstance(url, str) else url.render_as_string(hide_password=False))
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Aplica as migrations conectando ao banco."""
    connection: Connection | None = config.attributes.get("connection")
    if connection is not None:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_db_engine(_database_url())
    try:
        with engine.connect() as conn:
            _configure(connection=conn)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
