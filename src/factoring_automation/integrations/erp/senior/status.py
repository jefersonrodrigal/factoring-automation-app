"""Situações do título a receber (``sitTit``/``sitAnt``) do Senior G5/G6.

Códigos e descrições transcritos da documentação oficial do web service
``com.senior.g5.co.prj.contasreceber`` (5.10.4). A classificação interna
(aberto/liquidado/cancelado) segue o prefixo/descrição de cada código.
Validar contra a versão instalada antes da produção.
"""

from __future__ import annotations

from factoring_automation.domain.enums import ReceivableStatus

SENIOR_SITUATIONS: dict[str, str] = {
    "AO": "Aberto ao Órgão de Proteção ao Crédito",
    "AN": "Aberto Negociação",
    "AA": "Aberto Advogado",
    "AB": "Aberto Normal",
    "AC": "Aberto Cartório",
    "AE": "Aberto Encontro de Contas",
    "AI": "Aberto Impostos",
    "AJ": "Aberto Retorno Jurídico",
    "AP": "Aberto Protestado",
    "AR": "Aberto Representante",
    "AS": "Aberto Suspenso",
    "AV": "Aberto Gestão de Pessoas",
    "AX": "Aberto Externo",
    "CA": "Cancelado",
    "CE": "Aberto CE (Preparação Cobrança Escritural)",
    "CO": "Aberto Cobrança",
    "LQ": "Liquidado Normal",
    "LC": "Liquidado Cartório",
    "LI": "Liquidado Impostos",
    "LM": "Liquidado Compensado",
    "LO": "Liquidado Cobrança",
    "LP": "Liquidado Protestado",
    "LS": "Liquidado Substituído",
    "LV": "Liquidado Gestão de Pessoas",
    "LX": "Liquidado Externo",
    "PE": "Aberto PE (Pagamento Eletrônico)",
}


def classify_situation(code: str) -> ReceivableStatus | None:
    """Classificação interna do código; ``None`` se o código não é documentado."""
    description = SENIOR_SITUATIONS.get(code.strip().upper())
    if description is None:
        return None
    if description.startswith("Liquidado"):
        return ReceivableStatus.PAID
    if description == "Cancelado":
        return ReceivableStatus.CANCELLED
    return ReceivableStatus.OPEN
