"""Portas (contratos abstratos) que o domínio e a aplicação exigem da infraestrutura."""

from factoring_automation.domain.interfaces.financial_import import (
    CheckpointStore,
    ErpConnector,
    FinancialImportUnitOfWork,
    ImportLockStore,
    ImportRunStore,
    TitleStore,
)
from factoring_automation.domain.interfaces.repository import (
    AppendOnlyRepository,
    ReadRepository,
    Repository,
    UnitOfWork,
)

__all__ = [
    "AppendOnlyRepository",
    "CheckpointStore",
    "ErpConnector",
    "FinancialImportUnitOfWork",
    "ImportLockStore",
    "ImportRunStore",
    "ReadRepository",
    "Repository",
    "TitleStore",
    "UnitOfWork",
]
