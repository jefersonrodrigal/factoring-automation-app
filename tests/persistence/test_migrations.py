"""As migrations Alembic devem produzir exatamente o esquema dos modelos."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from factoring_automation.infrastructure.persistence import Base, create_db_engine

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _config(url: str) -> Config:
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    config.attributes["skip_logging_config"] = True
    return config


def test_upgrade_matches_models_and_downgrade_is_clean(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    config = _config(url)

    command.upgrade(config, "head")
    engine = create_db_engine(url)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert set(Base.metadata.tables) <= tables
    assert diff == [], f"Modelos divergem das migrations: {diff}"

    command.downgrade(config, "base")
    with engine.connect() as conn:
        assert set(inspect(conn).get_table_names()) == {"alembic_version"}
    engine.dispose()
