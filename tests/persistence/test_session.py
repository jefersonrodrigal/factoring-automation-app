"""Gerenciamento de sessões, Unit of Work, engine e carga de demonstração."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from factoring_automation.core.config import load_settings
from factoring_automation.infrastructure.persistence import Database, create_db_engine
from factoring_automation.infrastructure.persistence.database import build_database_url
from factoring_automation.infrastructure.persistence.models import Company
from factoring_automation.infrastructure.persistence.seed import seed_demo_data
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from tests.factories import TODAY

if TYPE_CHECKING:
    from pathlib import Path

    from factoring_automation.domain.interfaces import (
        AppendOnlyRepository,
        Repository,
        UnitOfWork,
    )
    from factoring_automation.infrastructure.persistence.models import AuditLog

CNPJ = "11222333000181"


def _company() -> Company:
    return Company(legal_name="ACME", cnpj=CNPJ)


def test_unit_of_work_without_commit_rolls_back(database: Database) -> None:
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        uow.companies.add(_company())

    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.companies.count() == 0


def test_unit_of_work_commit_persists(database: Database) -> None:
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        uow.companies.add(_company())
        uow.commit()

    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.companies.get_by_cnpj(CNPJ) is not None


def test_unit_of_work_rolls_back_on_exception(database: Database) -> None:
    with pytest.raises(RuntimeError), SqlAlchemyUnitOfWork(database.session_factory) as uow:
        uow.companies.add(_company())
        raise RuntimeError

    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.companies.count() == 0


def test_unit_of_work_session_requires_context(database: Database) -> None:
    with pytest.raises(RuntimeError, match="não iniciada"):
        _ = SqlAlchemyUnitOfWork(database.session_factory).session


def test_session_scope_commits_and_rolls_back(database: Database) -> None:
    with database.session_scope() as session:
        session.add(_company())

    with pytest.raises(ValueError, match="falha"), database.session_scope() as session:
        session.add(Company(legal_name="Outra", cnpj="11444777000161"))
        session.flush()
        raise ValueError("falha")

    with database.session_scope() as session:
        assert session.query(Company).count() == 1


def test_sqlite_enforces_foreign_keys(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()


def test_database_from_settings_builds_url_and_hides_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    password = "p@ss:w/rd%1"  # caracteres que quebrariam uma URL montada à mão
    monkeypatch.setenv("DB_USER", "app_user")
    monkeypatch.setenv("DB_PASSWORD", password)
    monkeypatch.setenv("DB_HOST", "db.local")
    monkeypatch.setenv("DB_PORT", "6543")
    monkeypatch.setenv("DATABASE", "factoring_db")
    settings = load_settings(env_file=None)

    url = build_database_url(settings)
    database = Database.from_settings(settings)

    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.host, url.port, url.database) == (
        "app_user",
        "db.local",
        6543,
        "factoring_db",
    )
    assert url.password == password
    assert make_url(url.render_as_string(hide_password=False)).password == password
    assert password not in database.safe_url
    assert password not in str(settings.model_dump())
    assert database.engine.dialect.name == "postgresql"
    database.dispose()


def test_seed_demo_data_is_idempotent(database: Database) -> None:
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        summary = seed_demo_data(uow, reference_date=TODAY)
        uow.commit()

    assert summary.receivables == 6
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        assert uow.receivables.count() == 6
        assert uow.borderos.count() == 1
        assert seed_demo_data(uow).receivables == 0


def test_repositories_satisfy_domain_ports(database: Database) -> None:
    """Verificado pelo mypy: as implementações atendem às portas do domínio."""
    unit_of_work: UnitOfWork = SqlAlchemyUnitOfWork(database.session_factory)
    with SqlAlchemyUnitOfWork(database.session_factory) as uow:
        companies: Repository[Company] = uow.companies
        audit: AppendOnlyRepository[AuditLog] = uow.audit_logs
        assert companies.count() == 0
        assert audit.count() == 0
    assert unit_of_work is not None
