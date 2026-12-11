"""Conector Senior G5/G6 — Contas a Receber (somente leitura).

Modos (parâmetros conforme a documentação oficial do web service
``com.senior.g5.co.prj.contasreceber``):

- ``EXPORT_CHANGED`` / ``EXPORT_ALL``: porta **Exportar** com ``tipoIntegracao`` ``A``
  (somente alterados) ou ``T`` (todos). Cada chamada retorna um ``numeroLote``; repete
  enquanto ``finalizaramRegistros = N``. Após o processamento local bem-sucedido, os
  lotes podem ser confirmados (``com.senior.g5.co.int.geral.exportacao``/``Confirmar``,
  código de integração 85) — opcional e desligado por padrão.
- ``QUERY``: porta **ConsultarGeral**, paginada por ``indicePagina``/``limitePagina``,
  sem efeito sobre o controle de exportação.

Nenhuma operação de inclusão, alteração, baixa ou exclusão de títulos é realizada.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from factoring_automation.core.logger import get_logger
from factoring_automation.domain.exceptions import ErpServiceError
from factoring_automation.domain.finance import RecordLocation
from factoring_automation.domain.finance.import_run import ImportSource, SourceType
from factoring_automation.integrations.erp.fields import SENIOR_TO_CANONICAL
from factoring_automation.integrations.erp.record import build_record
from factoring_automation.integrations.erp.senior.config import (
    CONTAS_RECEBER_INTEGRATION_CODE,
    CONTAS_RECEBER_SERVICE,
    EXPORTACAO_SERVICE,
)
from factoring_automation.integrations.erp.senior.customers import NullCustomerNameResolver
from factoring_automation.integrations.erp.senior.soap_client import (
    Params,
    child_text,
    children,
    element_to_dict,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from xml.etree.ElementTree import Element

    from factoring_automation.domain.finance import ParsedRecord
    from factoring_automation.integrations.erp.senior.customers import CustomerNameResolver
    from factoring_automation.integrations.erp.senior.soap_client import SeniorSoapClient

logger = get_logger(__name__)


class SeniorReadMode(StrEnum):
    """Forma de leitura no Senior."""

    EXPORT_CHANGED = "A"  # Exportar, tipoIntegracao = A (Somente Alterados)
    EXPORT_ALL = "T"  # Exportar, tipoIntegracao = T (Todos)
    QUERY = "query"  # ConsultarGeral


class SeniorSoapConnector:
    """Implementa ``ErpConnector`` sobre os web services SOAP do Senior."""

    def __init__(
        self,
        client: SeniorSoapClient,
        *,
        company_code: int,
        branch_code: int,
        mode: SeniorReadMode = SeniorReadMode.EXPORT_CHANGED,
        title_types: tuple[str, ...] = (),
        customer_codes: tuple[int, ...] = (),
        customer_names: CustomerNameResolver | None = None,
        source_type: SourceType = SourceType.SENIOR_SOAP,
    ) -> None:
        self._client = client
        self._config = client.config
        self._company = company_code
        self._branch = branch_code
        self._mode = mode
        self._title_types = title_types
        self._customer_codes = customer_codes
        self._names = customer_names or NullCustomerNameResolver()
        self._source_type = source_type
        self._batches: list[int] = []

    @property
    def source(self) -> ImportSource:
        """Origem: serviço, empresa, filial e modo."""
        scope = f"senior:emp={self._company}:fil={self._branch}"
        return ImportSource(
            source_type=self._source_type,
            name=f"{CONTAS_RECEBER_SERVICE} ({self._mode.name})",
            scope=scope,
        )

    @property
    def batch_numbers(self) -> tuple[int, ...]:
        """Lotes (``numeroLote``) recebidos na leitura atual."""
        return tuple(self._batches)

    def iter_records(self, checkpoint: str | None = None) -> Iterator[ParsedRecord]:
        """Lê os títulos conforme o modo configurado.

        Raises:
            ErpIntegrationError: falha de comunicação/serviço (propagada ao serviço de
                importação, que encerra a execução sem checkpoint nem confirmação).
        """
        self._batches = []
        if checkpoint:
            logger.info("Último lote confirmado anteriormente: %s", checkpoint)
        if self._mode is SeniorReadMode.QUERY:
            yield from self._query()
        else:
            yield from self._export()

    # --- Exportar -------------------------------------------------------------
    def _export_params(self) -> Params:
        params: Params = [
            ("codEmp", self._company),
            ("codFil", self._branch),
            ("identificadorSistema", self._config.system_id),
            ("tipoIntegracao", self._mode.value),
            ("quantidadeRegistros", self._config.page_size),
        ]
        if len(self._title_types) == 1:
            params.append(("codTpt", self._title_types[0]))
        if self._customer_codes:
            params.append(("filtroClientes", [("codCli", list(self._customer_codes))]))
        return params

    def _export(self) -> Iterator[ParsedRecord]:
        for _ in range(self._config.max_batches_per_run):
            result = self._client.call(CONTAS_RECEBER_SERVICE, "Exportar", self._export_params())
            lot_text = child_text(result, "numeroLote")
            lot = int(lot_text) if lot_text and lot_text.lstrip("-").isdigit() else None
            items = children(result, "contaReceber")
            if lot is not None and items:
                self._batches.append(lot)
            reference = f"lote {lot}" if lot is not None else "Exportar"
            yield from self._records(items, reference)
            if child_text(result, "finalizaramRegistros") != "N" or not items:
                return
        raise ErpServiceError(
            f"Limite de {self._config.max_batches_per_run} lotes por execução atingido."
        )

    # --- ConsultarGeral -------------------------------------------------------
    def _query(self) -> Iterator[ParsedRecord]:
        limit = self._config.page_size
        offset = 1
        while True:
            params: Params = [
                ("codEmp", self._company),
                ("codFil", self._branch),
                ("identificadorSistema", self._config.system_id),
                ("indicePagina", offset),
                ("limitePagina", limit),
            ]
            if self._title_types:
                params.append(("codTpt", [("codTpt", list(self._title_types))]))
            if self._customer_codes:
                params.append(("codCli", [("codCli", list(self._customer_codes))]))
            result = self._client.call(CONTAS_RECEBER_SERVICE, "ConsultarGeral", params)
            items = children(result, "contaReceber")
            yield from self._records(items, f"página {offset}-{offset + len(items) - 1}")
            if len(items) < limit:
                return
            offset += len(items)

    # --- Normalização -----------------------------------------------------------
    def _records(self, items: list[Element], reference: str) -> Iterator[ParsedRecord]:
        for index, item in enumerate(items, start=1):
            raw = element_to_dict(item)
            values: dict[str, object] = {
                canonical: raw.get(senior) for senior, canonical in SENIOR_TO_CANONICAL.items()
            }
            name = None
            company, customer = raw.get("codEmp"), raw.get("codCli")
            if company and customer:
                name = self._names.resolve(company, customer)
            yield build_record(
                values,
                RecordLocation(reference=f"{reference}, item {index}"),
                customer_name=name,
            )

    # --- Checkpoint e confirmação ------------------------------------------------
    def next_checkpoint(self) -> str | None:
        """Último lote lido (informativo; o Senior controla as pendências)."""
        return str(self._batches[-1]) if self._batches else None

    def acknowledge(self) -> None:
        """Confirma os lotes exportados, se habilitado (``SENIOR_CONFIRM_BATCHES``)."""
        if self._mode is SeniorReadMode.QUERY or not self._batches:
            return
        if not self._config.confirm_batches:
            logger.info(
                "Confirmação de lotes desabilitada; lotes %s não confirmados.", self._batches
            )
            return
        for lot in self._batches:
            self._client.call(
                EXPORTACAO_SERVICE,
                "Confirmar",
                [
                    ("codEmp", self._company),
                    ("codFil", self._branch),
                    ("lote", [("ideInt", CONTAS_RECEBER_INTEGRATION_CODE), ("numLot", lot)]),
                    ("sigInt", self._config.system_id),
                ],
            )
            logger.info("Lote %s confirmado no Senior.", lot)
