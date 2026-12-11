"""Enumerações de status e classificações do domínio de factoring.

Os valores (strings em minúsculas) são persistidos no banco: alterá-los exige migration.
"""

from enum import StrEnum


class ReceivableStatus(StrEnum):
    """Ciclo de vida de um recebível (título)."""

    OPEN = "open"  # importado do ERP, disponível para análise
    IN_BORDERO = "in_bordero"  # incluído em borderô ativo
    ASSIGNED = "assigned"  # cedido à factoring (borderô liquidado)
    PAID = "paid"  # liquidado pelo sacado
    CANCELLED = "cancelled"  # cancelado no ERP


class BorderoStatus(StrEnum):
    """Ciclo de vida de um borderô."""

    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    SETTLED = "settled"
    CANCELLED = "cancelled"

    @property
    def is_editable(self) -> bool:
        """Itens só podem ser incluídos ou removidos em rascunho."""
        return self is BorderoStatus.DRAFT

    @property
    def is_closed(self) -> bool:
        """Borderô encerrado sem cessão: libera os recebíveis para nova operação."""
        return self in {BorderoStatus.REJECTED, BorderoStatus.CANCELLED}


class DocumentType(StrEnum):
    """Tipos de documento armazenados."""

    INVOICE_XML = "invoice_xml"
    INVOICE_PDF = "invoice_pdf"
    BORDERO_PDF = "bordero_pdf"
    CONTRACT = "contract"
    OTHER = "other"


class ProcessingType(StrEnum):
    """Tipos de execução de processamento."""

    ERP_IMPORT = "erp_import"
    VALIDATION = "validation"
    BORDERO_SUBMISSION = "bordero_submission"
    REPORT = "report"


class ProcessingStatus(StrEnum):
    """Situação de uma execução de processamento."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ValidationResult(StrEnum):
    """Resultado de uma regra de validação aplicada a um recebível."""

    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


class UserRole(StrEnum):
    """Perfis de acesso."""

    ADMIN = "admin"
    OPERATOR = "operator"
    APPROVER = "approver"
    VIEWER = "viewer"


class ApprovalDecision(StrEnum):
    """Decisão de uma aprovação de borderô."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AuditAction(StrEnum):
    """Ações registradas no log de auditoria."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    STATUS_CHANGE = "status_change"
