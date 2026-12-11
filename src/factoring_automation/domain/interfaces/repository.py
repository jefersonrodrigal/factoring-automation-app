"""Portas genéricas de persistência.

A aplicação depende destes contratos; a infraestrutura fornece as implementações.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self

if TYPE_CHECKING:
    from collections.abc import Sequence
    from types import TracebackType
    from uuid import UUID


class ReadRepository[T](Protocol):
    """Leitura de entidades por identificador."""

    def get(self, entity_id: UUID) -> T | None: ...
    def get_or_raise(self, entity_id: UUID) -> T: ...
    def list(self, *, limit: int = 100, offset: int = 0) -> Sequence[T]: ...
    def count(self) -> int: ...


class AppendOnlyRepository[T](ReadRepository[T], Protocol):
    """Repositório de registros imutáveis (histórico, auditoria)."""

    def add(self, entity: T) -> T: ...


class Repository[T](AppendOnlyRepository[T], Protocol):
    """Repositório com CRUD completo."""

    def update(self, entity: T, **changes: object) -> T: ...
    def delete(self, entity: T) -> None: ...


class UnitOfWork(Protocol):
    """Delimita uma transação de negócio: tudo é confirmado ou nada é."""

    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
