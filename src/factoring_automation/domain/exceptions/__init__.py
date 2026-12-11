"""Exceções de domínio que expressam violações de regras de negócio."""

from factoring_automation.domain.exceptions.base import DomainError, InvalidCnpjError
from factoring_automation.domain.exceptions.bordero import (
    BorderoNotEditableError,
    IncompatibleReceivableError,
    ReceivableAlreadyInBorderoError,
)
from factoring_automation.domain.exceptions.integration import (
    AlreadyImportedError,
    ErpIntegrationError,
    ErpServiceError,
    ErpUnavailableError,
    ImportInProgressError,
    InvalidImportFileError,
    MissingCustomerNameError,
    MissingReferenceDataError,
    PermissionDeniedError,
    UnknownCompanyError,
)

__all__ = [
    "AlreadyImportedError",
    "BorderoNotEditableError",
    "DomainError",
    "ErpIntegrationError",
    "ErpServiceError",
    "ErpUnavailableError",
    "ImportInProgressError",
    "IncompatibleReceivableError",
    "InvalidCnpjError",
    "InvalidImportFileError",
    "MissingCustomerNameError",
    "MissingReferenceDataError",
    "PermissionDeniedError",
    "ReceivableAlreadyInBorderoError",
    "UnknownCompanyError",
]
