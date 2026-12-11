"""Repositórios genéricos sobre SQLAlchemy 2.0.

As operações fazem ``flush`` (não ``commit``): a confirmação da transação é
responsabilidade da Unit of Work, permitindo agrupar várias operações.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from factoring_automation.infrastructure.persistence.base import Base
from factoring_automation.infrastructure.persistence.exceptions import (
    EntityNotFoundError,
    IntegrityViolationError,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.orm import Session


class AppendOnlySqlAlchemyRepository[ModelT: Base]:
    """Criação e leitura. Base para registros imutáveis (auditoria, histórico)."""

    model: ClassVar[type[Base]]

    def __init__(self, session: Session) -> None:
        self.session = session

    @property
    def _model(self) -> type[ModelT]:
        return self.model  # type: ignore[return-value]

    def flush(self) -> None:
        """Envia as alterações pendentes ao banco, convertendo erros de integridade."""
        try:
            self.session.flush()
        except IntegrityError as exc:
            raise IntegrityViolationError(
                f"Violação de integridade em {self._model.__name__}: {exc.orig}"
            ) from exc

    def add(self, entity: ModelT) -> ModelT:
        """Insere a entidade e a retorna com o identificador preenchido."""
        self.session.add(entity)
        self.flush()
        return entity

    def get(self, entity_id: UUID) -> ModelT | None:
        """Busca por chave primária."""
        return self.session.get(self._model, entity_id)

    def get_or_raise(self, entity_id: UUID) -> ModelT:
        """Busca por chave primária ou lança ``EntityNotFoundError``."""
        entity = self.get(entity_id)
        if entity is None:
            raise EntityNotFoundError(self._model.__name__, entity_id)
        return entity

    def list(self, *, limit: int = 100, offset: int = 0) -> Sequence[ModelT]:
        """Lista com paginação, em ordem de criação."""
        order = getattr(self._model, "created_at", None)
        stmt = select(self._model).limit(limit).offset(offset)
        if order is not None:
            stmt = stmt.order_by(order, self._model.id)  # type: ignore[attr-defined]
        return self.session.scalars(stmt).all()

    def count(self) -> int:
        """Quantidade total de registros."""
        return self.session.scalar(select(func.count()).select_from(self._model)) or 0


class SqlAlchemyRepository[ModelT: Base](AppendOnlySqlAlchemyRepository[ModelT]):
    """CRUD completo."""

    def update(self, entity: ModelT, **changes: object) -> ModelT:
        """Altera colunas mapeadas da entidade.

        Raises:
            AttributeError: se algum campo não for uma coluna do modelo.
        """
        columns = inspect(self._model).columns.keys()
        unknown = set(changes) - set(columns)
        if unknown:
            raise AttributeError(f"Campos inexistentes em {self._model.__name__}: {unknown}")
        for field, value in changes.items():
            setattr(entity, field, value)
        self.flush()
        return entity

    def delete(self, entity: ModelT) -> None:
        """Remove a entidade."""
        self.session.delete(entity)
        self.flush()
