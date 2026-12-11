"""Modelo financeiro interno de Contas a Receber.

Todos os conectores de ERP (arquivo, Senior SOAP, simulador) entregam os dados neste
formato. As regras de validação, comparação e histórico dependem apenas dele.
"""

from factoring_automation.domain.finance.changes import FinancialChange, diff_financial
from factoring_automation.domain.finance.models import (
    FinancialTitle,
    IssueSeverity,
    ParsedRecord,
    RecordIssue,
    RecordLocation,
    StoredTitle,
    TitleKey,
)
from factoring_automation.domain.finance.validation import validate_title

__all__ = [
    "FinancialChange",
    "FinancialTitle",
    "IssueSeverity",
    "ParsedRecord",
    "RecordIssue",
    "RecordLocation",
    "StoredTitle",
    "TitleKey",
    "diff_financial",
    "validate_title",
]
