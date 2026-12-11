"""Conversão de um registro de origem (campos canônicos) para o modelo interno.

É o ponto único de normalização: arquivo e Senior SOAP passam por aqui, garantindo
que todos os conectores entreguem exatamente o mesmo ``FinancialTitle``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from factoring_automation.domain.enums import ReceivableStatus
from factoring_automation.domain.finance import (
    FinancialTitle,
    IssueSeverity,
    ParsedRecord,
    RecordIssue,
    TitleKey,
    validate_title,
)
from factoring_automation.integrations.erp.fields import FIELDS_BY_NAME
from factoring_automation.integrations.erp.normalization import (
    NormalizationError,
    clean_text,
    is_blank,
    parse_code,
    parse_date,
    parse_datetime,
    parse_document,
    parse_money,
)
from factoring_automation.integrations.erp.senior.status import classify_situation

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from factoring_automation.domain.finance import RecordLocation

# Identificadores originais preservados em ``source_identifiers`` (nomes Senior).
_IDENTIFIER_FIELDS = (
    "codigo_empresa",
    "codigo_filial",
    "tipo_titulo",
    "numero_titulo",
    "codigo_cliente",
    "situacao",
    "situacao_anterior",
    "filial_nota_fiscal",
    "serie_nota_fiscal",
    "numero_nota_fiscal",
)
_INVOICE_REFERENCE_FIELDS = ("filial_nota_fiscal", "serie_nota_fiscal", "numero_nota_fiscal")


def _source_name(field: str) -> str:
    spec = FIELDS_BY_NAME[field]
    return spec.senior_name or spec.name


def _billing_reference(values: Mapping[str, object]) -> dict[str, str] | None:
    """Identificador do faturamento.

    Não se assume correspondência com um único campo: se a origem informar um
    identificador explícito ele é usado; caso contrário guarda-se a referência
    composta da nota fiscal (filial + série + número), quando existir.
    """
    explicit = clean_text(values.get("identificador_faturamento"))
    if explicit:
        return {"identificador": explicit}
    parts = {
        _source_name(f): text
        for f in _INVOICE_REFERENCE_FIELDS
        if (text := clean_text(values.get(f))) is not None
    }
    return parts if "numNfv" in parts else None


def build_record(
    values: Mapping[str, object],
    location: RecordLocation,
    *,
    customer_name: str | None = None,
) -> ParsedRecord:
    """Normaliza e valida um registro com chaves canônicas (ver ``fields.FIELDS``)."""
    if all(is_blank(v) for v in values.values()):
        return ParsedRecord(location=location, title=None, is_blank=True)

    issues: list[RecordIssue] = []

    def fail(error: NormalizationError) -> None:
        issues.append(
            RecordIssue("invalid_value", error.message, field_name=error.field, location=location)
        )

    def attempt[T](func: Callable[..., T], *args: object) -> T | None:
        try:
            return func(*args)
        except NormalizationError as exc:
            fail(exc)
            return None

    company = attempt(parse_code, values.get("codigo_empresa"), "codigo_empresa", True)
    branch = attempt(parse_code, values.get("codigo_filial"), "codigo_filial", True)
    title_type = attempt(parse_code, values.get("tipo_titulo"), "tipo_titulo", True)
    number = attempt(parse_code, values.get("numero_titulo"), "numero_titulo", True)
    key: TitleKey | None = None
    if company and branch and title_type and number:
        key = TitleKey(str(company), str(branch), str(title_type), str(number))
    key_text = key.external_id if key else None

    situation = clean_text(values.get("situacao"))
    status = classify_situation(situation) if situation else None
    if situation is None:
        issues.append(
            RecordIssue(
                "missing_value",
                "Situação financeira vazia.",
                field_name="situacao",
                location=location,
            )
        )
    elif status is None:
        issues.append(
            RecordIssue(
                "unknown_status",
                f"Situação {situation!r} não documentada.",
                field_name="situacao",
                location=location,
            )
        )
    excluded = (clean_text(values.get("excluido")) or "").upper() == "S"
    if excluded:
        status = ReceivableStatus.CANCELLED
        issues.append(
            RecordIssue(
                "erp_deleted",
                "Título marcado como excluído no ERP (indExc=S).",
                field_name="excluido",
                severity=IssueSeverity.WARNING,
                location=location,
            )
        )

    issue_date = attempt(parse_date, values.get("data_emissao"), "data_emissao")
    due_date = attempt(parse_date, values.get("data_vencimento"), "data_vencimento")
    original = attempt(parse_money, values.get("valor_original"), "valor_original")
    balance = attempt(parse_money, values.get("saldo_aberto"), "saldo_aberto")
    document = attempt(parse_document, values.get("cnpj_cliente"), "cnpj_cliente")
    updated_at = attempt(
        parse_datetime, values.get("data_ultima_atualizacao"), "data_ultima_atualizacao"
    )

    issues = [
        RecordIssue(i.code, i.message, i.field_name, i.severity, i.location, key_text)
        for i in issues
    ]
    if (
        key is None
        or status is None
        or situation is None
        or issue_date is None
        or due_date is None
        or original is None
        or balance is None
        or document is None
    ):
        return ParsedRecord(location=location, title=None, issues=tuple(issues))

    title = FinancialTitle(
        key=key,
        invoice_number=clean_text(values.get("numero_nota_fiscal")),
        customer_document=str(document),
        customer_name=clean_text(values.get("razao_social")) or customer_name,
        issue_date=issue_date,
        due_date=due_date,
        original_amount=original,
        open_balance=balance,
        status=status,
        erp_status=situation.upper(),
        erp_previous_status=clean_text(values.get("situacao_anterior")),
        erp_customer_code=clean_text(values.get("codigo_cliente")),
        invoice_series=clean_text(values.get("serie_nota_fiscal")),
        installment_number=clean_text(values.get("numero_parcela")),
        billing_reference=_billing_reference(values),
        erp_updated_at=updated_at,
        source_identifiers={
            _source_name(f): text
            for f in _IDENTIFIER_FIELDS
            if (text := clean_text(values.get(f))) is not None
        },
    )
    issues.extend(validate_title(title, location))
    return ParsedRecord(location=location, title=title, issues=tuple(issues))
