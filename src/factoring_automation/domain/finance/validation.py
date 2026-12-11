"""Validação de negócio do título normalizado (independente da origem)."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from factoring_automation.domain.finance.models import RecordIssue, RecordLocation
from factoring_automation.domain.value_objects import is_valid_cnpj

if TYPE_CHECKING:
    from factoring_automation.domain.finance.models import FinancialTitle

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999999.99")  # NUMERIC(15, 2)


def validate_title(
    title: FinancialTitle, location: RecordLocation | None = None
) -> list[RecordIssue]:
    """Aplica as regras de integridade financeira; retorna as inconsistências."""
    loc = location or RecordLocation()
    key = title.key.external_id
    issues: list[RecordIssue] = []

    def error(code: str, message: str, field: str) -> None:
        issues.append(RecordIssue(code, message, field_name=field, location=loc, title_key=key))

    if not is_valid_cnpj(title.customer_document):
        error("invalid_cnpj", f"CNPJ do cliente inválido: {title.customer_document!r}", "cnpj")
    for name, value in (
        ("original_amount", title.original_amount),
        ("open_balance", title.open_balance),
    ):
        if value != value.quantize(CENT):
            error("amount_precision", f"{name} com mais de 2 casas decimais: {value}", name)
        if value > MAX_AMOUNT:
            error("amount_too_large", f"{name} excede o limite suportado: {value}", name)
    if title.original_amount <= ZERO:
        error(
            "original_amount_not_positive",
            "Valor original deve ser maior que zero.",
            "original_amount",
        )
    if title.open_balance < ZERO:
        error("open_balance_negative", "Saldo em aberto não pode ser negativo.", "open_balance")
    if title.open_balance > title.original_amount:
        error(
            "open_balance_exceeds_original",
            f"Saldo em aberto ({title.open_balance}) maior que o valor original "
            f"({title.original_amount}).",
            "open_balance",
        )
    if title.due_date < title.issue_date:
        error("due_before_issue", "Vencimento anterior à emissão.", "due_date")
    return issues
