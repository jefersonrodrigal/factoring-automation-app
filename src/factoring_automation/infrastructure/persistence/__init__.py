"""Persistência: conexão com banco de dados, sessões e mapeamentos."""

from factoring_automation.infrastructure.persistence.base import Base
from factoring_automation.infrastructure.persistence.database import Database, create_db_engine
from factoring_automation.infrastructure.persistence.exceptions import (
    EntityNotFoundError,
    IntegrityViolationError,
    PersistenceError,
)

__all__ = [
    "Base",
    "Database",
    "EntityNotFoundError",
    "IntegrityViolationError",
    "PersistenceError",
    "create_db_engine",
]
