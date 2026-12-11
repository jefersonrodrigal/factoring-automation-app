"""Estruturas imutáveis do modelo financeiro interno."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date, datetime
    from decimal import Decimal
    from uuid import UUID

    from factoring_automation.domain.enums import ReceivableStatus

KEY_SEPARATOR = "|"


@dataclass(frozen=True, slots=True, order=True)
class TitleKey:
    """Identificação única do título: empresa + filial + tipo + número.

    Composição inicial definida para o Senior G5/G6. A unicidade deve ser confirmada
    no ambiente real antes da produção. CNPJ, nota fiscal ou valor isolados **nunca**
    identificam um título.
    """

    company_code: str
    branch_code: str
    title_type: str
    title_number: str

    def __post_init__(self) -> None:
        for name in ("company_code", "branch_code", "title_type", "title_number"):
            value = getattr(self, name)
            if not value or KEY_SEPARATOR in value:
                raise ValueError(f"Componente inválido da chave do título: {name}={value!r}")

    @property
    def external_id(self) -> str:
        """Representação textual estável, gravada em ``receivables.erp_external_id``."""
        return KEY_SEPARATOR.join(
            (self.company_code, self.branch_code, self.title_type, self.title_number)
        )

    @classmethod
    def from_external_id(cls, value: str) -> TitleKey:
        """Reconstrói a chave a partir de ``external_id``."""
        parts = value.split(KEY_SEPARATOR)
        if len(parts) != 4:  # noqa: PLR2004
            raise ValueError(f"Identificador externo inválido: {value!r}")
        return cls(*parts)

    def __str__(self) -> str:
        return self.external_id


@dataclass(frozen=True, slots=True)
class FinancialTitle:
    """Título de Contas a Receber no modelo interno.

    ``erp_status`` e ``erp_previous_status`` guardam os códigos originais do ERP
    (ex.: ``sitTit``/``sitAnt`` do Senior); ``status`` é a classificação interna.
    ``source_identifiers`` preserva os identificadores originais recebidos.
    """

    key: TitleKey
    invoice_number: str | None
    customer_document: str
    customer_name: str | None
    issue_date: date
    due_date: date
    original_amount: Decimal
    open_balance: Decimal
    status: ReceivableStatus
    erp_status: str
    erp_previous_status: str | None = None
    erp_customer_code: str | None = None
    invoice_series: str | None = None
    installment_number: str | None = None
    billing_reference: Mapping[str, str] | None = None
    erp_updated_at: datetime | None = None
    source_identifiers: Mapping[str, str] = field(default_factory=dict)

    def financial_fingerprint(self) -> dict[str, str | None]:
        """Campos que definem a versão do registro (ordem e formato estáveis)."""
        return {
            "key": self.key.external_id,
            "invoice_number": self.invoice_number,
            "invoice_series": self.invoice_series,
            "installment_number": self.installment_number,
            "customer_document": self.customer_document,
            "customer_name": self.customer_name,
            "erp_customer_code": self.erp_customer_code,
            "issue_date": self.issue_date.isoformat(),
            "due_date": self.due_date.isoformat(),
            "original_amount": f"{self.original_amount:.2f}",
            "open_balance": f"{self.open_balance:.2f}",
            "erp_status": self.erp_status,
            "erp_previous_status": self.erp_previous_status,
            "billing_reference": json.dumps(
                dict(sorted((self.billing_reference or {}).items())), ensure_ascii=False
            ),
        }

    @property
    def record_hash(self) -> str:
        """SHA-256 da versão do registro: igual = inalterado."""
        payload = json.dumps(self.financial_fingerprint(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class StoredTitle:
    """Situação atual do título no banco local (o que importa para comparação)."""

    receivable_id: UUID
    key: TitleKey
    original_amount: Decimal
    open_balance: Decimal
    status: ReceivableStatus
    erp_status: str | None
    record_hash: str | None


class IssueSeverity(StrEnum):
    """Gravidade de uma inconsistência."""

    ERROR = "error"  # o registro não é importado
    WARNING = "warning"  # o registro é importado, com alerta


@dataclass(frozen=True, slots=True)
class RecordLocation:
    """Origem do registro: linha do arquivo ou referência do lote/página do ERP."""

    line_number: int | None = None
    reference: str | None = None

    def __str__(self) -> str:
        parts = []
        if self.line_number is not None:
            parts.append(f"linha {self.line_number}")
        if self.reference:
            parts.append(self.reference)
        return ", ".join(parts) or "origem desconhecida"


@dataclass(frozen=True, slots=True)
class RecordIssue:
    """Inconsistência individualizada por linha e/ou título."""

    code: str
    message: str
    field_name: str | None = None
    severity: IssueSeverity = IssueSeverity.ERROR
    location: RecordLocation = field(default_factory=RecordLocation)
    title_key: str | None = None

    @property
    def is_error(self) -> bool:
        """Erros impedem a importação do registro."""
        return self.severity is IssueSeverity.ERROR


@dataclass(frozen=True, slots=True)
class ParsedRecord:
    """Saída de um conector: título normalizado ou inconsistências."""

    location: RecordLocation
    title: FinancialTitle | None
    issues: tuple[RecordIssue, ...] = ()
    is_blank: bool = False

    @property
    def is_valid(self) -> bool:
        """Possui título e nenhuma inconsistência de gravidade erro."""
        return self.title is not None and not any(i.is_error for i in self.issues)
