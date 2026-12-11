"""Modelos ORM (SQLAlchemy 2.0). Importar este pacote registra todas as tabelas no metadata."""

from factoring_automation.infrastructure.persistence.models.audit import AuditLog
from factoring_automation.infrastructure.persistence.models.bordero import (
    Approval,
    Bordero,
    BorderoItem,
)
from factoring_automation.infrastructure.persistence.models.document import Document
from factoring_automation.infrastructure.persistence.models.erp_integration import (
    ErpImportBatch,
    ErpImportIssue,
    FinancialChangeLog,
    ImportLock,
    SyncCheckpoint,
)
from factoring_automation.infrastructure.persistence.models.party import (
    Company,
    Customer,
    FactoringCompany,
)
from factoring_automation.infrastructure.persistence.models.processing import (
    ProcessingRun,
    ValidationHistory,
)
from factoring_automation.infrastructure.persistence.models.receivable import Invoice, Receivable
from factoring_automation.infrastructure.persistence.models.user import User

__all__ = [
    "Approval",
    "AuditLog",
    "Bordero",
    "BorderoItem",
    "Company",
    "Customer",
    "Document",
    "ErpImportBatch",
    "ErpImportIssue",
    "FactoringCompany",
    "FinancialChangeLog",
    "ImportLock",
    "Invoice",
    "ProcessingRun",
    "Receivable",
    "SyncCheckpoint",
    "User",
    "ValidationHistory",
]

# Registra as proteções de histórico sempre que os modelos são carregados.
import factoring_automation.infrastructure.persistence.guards  # noqa: F401
