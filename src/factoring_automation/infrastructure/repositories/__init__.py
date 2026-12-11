"""Repositórios concretos que implementam as interfaces do domínio."""

from factoring_automation.infrastructure.repositories.base import (
    AppendOnlySqlAlchemyRepository,
    SqlAlchemyRepository,
)
from factoring_automation.infrastructure.repositories.repositories import (
    ApprovalRepository,
    AuditLogRepository,
    BorderoRepository,
    CompanyRepository,
    CustomerRepository,
    DocumentRepository,
    FactoringCompanyRepository,
    InvoiceRepository,
    ProcessingRunRepository,
    ReceivableRepository,
    UserRepository,
    ValidationHistoryRepository,
)

__all__ = [
    "AppendOnlySqlAlchemyRepository",
    "ApprovalRepository",
    "AuditLogRepository",
    "BorderoRepository",
    "CompanyRepository",
    "CustomerRepository",
    "DocumentRepository",
    "FactoringCompanyRepository",
    "InvoiceRepository",
    "ProcessingRunRepository",
    "ReceivableRepository",
    "SqlAlchemyRepository",
    "UserRepository",
    "ValidationHistoryRepository",
]
