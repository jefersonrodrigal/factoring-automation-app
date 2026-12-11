"""Detecção de alterações financeiras entre a versão local e a do ERP."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from decimal import Decimal

    from factoring_automation.domain.enums import ReceivableStatus
    from factoring_automation.domain.finance.models import FinancialTitle, StoredTitle


@dataclass(frozen=True, slots=True)
class FinancialChange:
    """Antes/depois de valor original, saldo e situação (rastreabilidade obrigatória)."""

    previous_original_amount: Decimal
    new_original_amount: Decimal
    previous_open_balance: Decimal
    new_open_balance: Decimal
    previous_erp_status: str | None
    new_erp_status: str
    previous_status: ReceivableStatus
    new_status: ReceivableStatus

    @property
    def changed_fields(self) -> tuple[str, ...]:
        """Nomes dos campos que mudaram."""
        pairs = {
            "original_amount": (self.previous_original_amount, self.new_original_amount),
            "open_balance": (self.previous_open_balance, self.new_open_balance),
            "erp_status": (self.previous_erp_status, self.new_erp_status),
            "status": (self.previous_status, self.new_status),
        }
        return tuple(name for name, (old, new) in pairs.items() if old != new)


def diff_financial(
    stored: StoredTitle, incoming: FinancialTitle, new_status: ReceivableStatus
) -> FinancialChange | None:
    """Retorna a alteração financeira, ou ``None`` se valores e situação não mudaram."""
    change = FinancialChange(
        previous_original_amount=stored.original_amount,
        new_original_amount=incoming.original_amount,
        previous_open_balance=stored.open_balance,
        new_open_balance=incoming.open_balance,
        previous_erp_status=stored.erp_status,
        new_erp_status=incoming.erp_status,
        previous_status=stored.status,
        new_status=new_status,
    )
    return change if change.changed_fields else None
