"""Apresentação do relatório de importação: texto, JSON e CSV de inconsistências."""

from __future__ import annotations

import csv
import io
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from factoring_automation.application.dto.import_report import ImportReport

COUNTER_LABELS = {
    "received": "Registros recebidos",
    "valid": "Registros válidos",
    "invalid": "Registros inválidos",
    "new": "Registros novos",
    "updated": "Registros atualizados",
    "unchanged": "Registros inalterados",
    "duplicated": "Registros duplicados",
    "errors": "Erros",
    "warnings": "Alertas",
    "blank_lines": "Linhas vazias ignoradas",
}
ISSUE_COLUMNS = ("linha", "referencia", "titulo", "campo", "gravidade", "codigo", "mensagem")


def report_to_dict(report: ImportReport) -> dict[str, Any]:
    """Estrutura serializável (sem dados de credenciais)."""
    return {
        "execucao": str(report.run_id),
        "origem": {
            "tipo": report.source.source_type.value,
            "nome": report.source.name,
            "escopo": report.source.scope,
            "sha256": report.source.sha256,
            "tamanho_bytes": report.source.size_bytes,
        },
        "resultado": report.outcome.value if report.outcome else None,
        "reprocessamento_de": str(report.reprocess_of) if report.reprocess_of else None,
        "inicio": report.started_at.isoformat(),
        "fim": report.finished_at.isoformat() if report.finished_at else None,
        "duracao_segundos": report.duration_seconds,
        "contadores": report.counters.as_dict(),
        "erro": report.error_message,
        "inconsistencias": [_issue_row(i) for i in report.issues],
    }


def report_to_json(report: ImportReport) -> str:
    """Relatório em JSON."""
    return json.dumps(report_to_dict(report), ensure_ascii=False, indent=2)


def _issue_row(issue: Any) -> dict[str, Any]:
    return {
        "linha": issue.location.line_number,
        "referencia": issue.location.reference,
        "titulo": issue.title_key,
        "campo": issue.field_name,
        "gravidade": issue.severity.value,
        "codigo": issue.code,
        "mensagem": issue.message,
    }


def issues_to_csv(report: ImportReport) -> str:
    """Inconsistências por linha/título em CSV (``;``, UTF-8)."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=ISSUE_COLUMNS, delimiter=";")
    writer.writeheader()
    for issue in report.issues:
        writer.writerow(_issue_row(issue))
    return buffer.getvalue()


def report_to_text(report: ImportReport) -> str:
    """Resumo legível."""
    duration = report.duration_seconds
    lines = [
        f"Importação {report.run_id}",
        f"Origem: {report.source.source_type.value} - {report.source.name}",
        f"Resultado: {report.outcome.value if report.outcome else 'em andamento'}",
        f"Processado em: {report.started_at:%d/%m/%Y %H:%M:%S} UTC",
        f"Duração: {duration:.2f}s" if duration is not None else "Duração: -",
    ]
    if report.reprocess_of:
        lines.append(f"Reprocessamento de: {report.reprocess_of}")
    if report.error_message:
        lines.append(f"Erro: {report.error_message}")
    lines.append("")
    lines.extend(
        f"{COUNTER_LABELS[name]:<26} {value:>8}"
        for name, value in report.counters.as_dict().items()
    )
    if report.issues:
        lines.append("")
        lines.append("Inconsistências:")
        lines.extend(
            f"  [{i.severity.value}] {i.location} | título {i.title_key or '-'} | "
            f"{i.field_name or '-'}: {i.message}"
            for i in report.issues
        )
    return "\n".join(lines)
