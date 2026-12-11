"""Fixtures de banco de dados.

Por padrão os testes usam SQLite em memória. Defina ``TEST_DATABASE_URL`` para
executar a mesma suíte contra um PostgreSQL (banco dedicado a testes: as tabelas
são criadas e todos os dados são apagados).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import delete

import factoring_automation.infrastructure.persistence.models  # noqa: F401
from factoring_automation.infrastructure.persistence import Base, Database
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from tests.factories import Factory

if TYPE_CHECKING:
    from collections.abc import Iterator

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or "sqlite://"


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    """Banco de testes com o esquema criado a partir dos modelos."""
    db = Database.from_url(TEST_DATABASE_URL)
    Base.metadata.drop_all(db.engine)
    Base.metadata.create_all(db.engine)
    yield db
    Base.metadata.drop_all(db.engine)
    db.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(database: Database) -> Iterator[None]:
    """Garante isolamento entre testes que fazem ``commit``."""
    yield
    with database.engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            # auto-referências (ex.: reprocessamento) são verificadas apenas no commit
            conn.exec_driver_sql("PRAGMA defer_foreign_keys = ON")
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(delete(table))


@pytest.fixture
def uow(database: Database) -> Iterator[SqlAlchemyUnitOfWork]:
    """Unit of Work aberta durante o teste (desfeita ao final se não houver commit)."""
    with SqlAlchemyUnitOfWork(database.session_factory) as unit_of_work:
        yield unit_of_work


@pytest.fixture
def factory(uow: SqlAlchemyUnitOfWork) -> Factory:
    """Fábrica de entidades ligada à Unit of Work do teste."""
    return Factory(uow)
