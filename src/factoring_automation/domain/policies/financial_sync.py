"""Regras de sincronização: o ERP é a autoridade sobre valores e situação financeira."""

from __future__ import annotations

from factoring_automation.domain.enums import ReceivableStatus, UserRole
from factoring_automation.domain.exceptions import PermissionDeniedError

# Situações locais de operação (borderô/cessão) que o ERP não conhece.
_LOCAL_WORKFLOW_STATUSES = frozenset({ReceivableStatus.IN_BORDERO, ReceivableStatus.ASSIGNED})
IMPORT_ROLES = frozenset({UserRole.ADMIN, UserRole.OPERATOR})


def resolve_internal_status(
    current: ReceivableStatus | None, erp_status: ReceivableStatus
) -> ReceivableStatus:
    """Define a situação interna a partir da classificação vinda do ERP.

    - Liquidação/cancelamento no ERP sempre prevalecem (autoridade financeira).
    - Título ainda aberto no ERP mantém a situação local de operação
      (``in_bordero``/``assigned``), que o ERP não representa.
    """
    if (
        erp_status is ReceivableStatus.OPEN
        and current is not None
        and current in _LOCAL_WORKFLOW_STATUSES
    ):
        return current
    return erp_status


def ensure_can_import(role: UserRole) -> None:
    """Somente administradores e operadores importam/sincronizam dados financeiros."""
    if role not in IMPORT_ROLES:
        raise PermissionDeniedError(f"Perfil {role.value!r} não pode importar títulos do ERP.")
