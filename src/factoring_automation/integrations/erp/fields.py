"""Campos canônicos do layout de importação e seus nomes de origem.

O nome canônico é usado nos cabeçalhos de arquivo (CSV/Excel). Os nomes Senior
(``codEmp``, ``numTit``...) vêm da documentação oficial do web service
``com.senior.g5.co.prj.contasreceber`` (porta Exportar/ConsultarGeral) e também são
aceitos como cabeçalho de arquivo. Campos sem correspondência documentada no Senior
(ex.: razão social, parcela) só existem no layout canônico.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Definição de um campo do layout."""

    name: str
    label: str
    senior_name: str | None = None
    required_column: bool = False
    aliases: tuple[str, ...] = ()


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("codigo_empresa", "Código da empresa", "codEmp", True, ("empresa",)),
    FieldSpec("codigo_filial", "Código da filial", "codFil", True, ("filial",)),
    FieldSpec("tipo_titulo", "Tipo do título", "codTpt", True),
    FieldSpec("numero_titulo", "Código/número do título", "numTit", True, ("codigo_titulo",)),
    FieldSpec("situacao", "Status financeiro (situação)", "sitTit", True, ("status",)),
    FieldSpec("situacao_anterior", "Situação anterior", "sitAnt"),
    FieldSpec("data_emissao", "Data de emissão", "datEmi", True, ("emissao",)),
    FieldSpec("data_vencimento", "Data de vencimento (original)", "vctOri", True, ("vencimento",)),
    FieldSpec("codigo_cliente", "Código do cliente no ERP", "codCli"),
    FieldSpec(
        "cnpj_cliente", "CNPJ do cliente (documento do sacado)", "docIdeSac", True, ("cnpj",)
    ),
    FieldSpec("razao_social", "Razão social do cliente", None, True, ("nome_cliente",)),
    FieldSpec("valor_original", "Valor original", "vlrOri", True),
    FieldSpec("saldo_aberto", "Saldo em aberto", "vlrAbe", True, ("saldo",)),
    FieldSpec("filial_nota_fiscal", "Filial da nota fiscal", "filNfv"),
    FieldSpec("serie_nota_fiscal", "Série da nota fiscal", "codSnf"),
    FieldSpec("numero_nota_fiscal", "Número da nota fiscal", "numNfv", True, ("nota_fiscal",)),
    FieldSpec("identificador_faturamento", "Identificador do faturamento", None, True),
    FieldSpec("numero_parcela", "Número da parcela", None, False, ("parcela",)),
    FieldSpec("data_ultima_atualizacao", "Data da última atualização", None),
    FieldSpec("excluido", "Título excluído no ERP (S/N)", "indExc"),
)

FIELDS_BY_NAME = {f.name: f for f in FIELDS}
REQUIRED_COLUMNS = tuple(f.name for f in FIELDS if f.required_column)

# Mapeamento documentado Senior -> canônico (retorno da porta Exportar/ConsultarGeral).
SENIOR_TO_CANONICAL = {f.senior_name: f.name for f in FIELDS if f.senior_name}
