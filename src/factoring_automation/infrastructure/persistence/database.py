"""Criação de engine e gerenciamento de sessões."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from factoring_automation.core.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import Iterator

    from factoring_automation.core.config import Settings

logger = get_logger(__name__)

POSTGRES_DRIVER = "postgresql+psycopg"


def build_database_url(settings: Settings) -> URL:
    """Monta a URL do PostgreSQL a partir de ``DB_USER``, ``DB_PASSWORD``, ``DB_HOST``,
    ``DB_PORT`` e ``DATABASE``.

    ``URL.create`` trata o escape: senhas com ``@``, ``:``, ``/`` ou ``%`` funcionam
    sem codificação manual.
    """
    return URL.create(
        drivername=POSTGRES_DRIVER,
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.database,
    )


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
    # O SQLite só aplica FOREIGN KEY (e ON DELETE) com este PRAGMA por conexão.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(
    url: str | URL,
    *,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
    pool_timeout: int = 30,
) -> Engine:
    """Cria a engine com opções adequadas ao dialeto (PostgreSQL ou SQLite)."""
    parsed = make_url(url)
    options: dict[str, Any] = {"echo": echo}

    if parsed.get_backend_name() == "sqlite":
        if parsed.database in {None, "", ":memory:"}:
            # Banco em memória: uma única conexão compartilhada entre threads.
            options |= {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
        engine = create_engine(parsed, **options)
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
        return engine

    options |= {
        "pool_size": pool_size,
        "max_overflow": max_overflow,
        "pool_timeout": pool_timeout,
        "pool_pre_ping": True,
    }
    return create_engine(parsed, **options)


class Database:
    """Agrupa engine e fábrica de sessões. Uma instância por processo."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    @classmethod
    def from_url(cls, url: str | URL, **engine_options: Any) -> Database:
        """Cria a partir de uma URL SQLAlchemy."""
        return cls(create_db_engine(url, **engine_options))

    @classmethod
    def from_settings(cls, settings: Settings) -> Database:
        """Cria a partir das configurações da aplicação."""
        return cls.from_url(
            build_database_url(settings),
            echo=settings.database_echo,
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
            pool_timeout=settings.database_pool_timeout,
        )

    @property
    def safe_url(self) -> str:
        """URL sem senha, segura para logs."""
        return self.engine.url.render_as_string(hide_password=True)

    def session(self) -> Session:
        """Abre uma nova sessão (o chamador é responsável por fechá-la)."""
        return self.session_factory()

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Sessão transacional: ``commit`` ao final, ``rollback`` em caso de erro."""
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("Transação desfeita (%s).", self.safe_url)
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Fecha todas as conexões do pool."""
        self.engine.dispose()
