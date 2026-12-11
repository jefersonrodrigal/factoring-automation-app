"""SIMULADOR de web services Senior G5/G6 para testes automatizados.

**Não é um ambiente Senior.** Reproduz, em memória, o contrato de dados documentado
das portas ``Exportar``/``ConsultarGeral`` (``com.senior.g5.co.prj.contasreceber``) e
``Confirmar`` (``com.senior.g5.co.int.geral.exportacao``), com dados fictícios:
CNPJs gerados (dígitos verificadores válidos), nomes de exemplo e domínio ``.invalid``.

Comportamentos não documentados (mensagens de erro, texto de falhas) são
**simulados** e marcados como tal nas respostas.

Uso: ``httpx.MockTransport(simulator.handle)`` ou ``simulator.transport()``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

import httpx
from defusedxml import ElementTree

from factoring_automation.domain.value_objects.cnpj import compute_check_digits
from factoring_automation.integrations.erp.senior.customers import MappingCustomerNameResolver
from factoring_automation.integrations.erp.senior.soap_client import (
    child_text,
    children,
    local_name,
)

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element

SIMULATOR_NOTICE = "SIMULADOR - ambiente fictício, não é o Senior G5/G6"
DEFAULT_PAGE_LIMIT = 100  # padrão informado para limitePagina na documentação


def fake_cnpj(base12: str) -> str:
    """CNPJ fictício com dígitos verificadores válidos."""
    return base12 + compute_check_digits(base12)


@dataclass
class SimulatedTitle:
    """Título fictício com os campos documentados (nomes Senior)."""

    codEmp: int  # noqa: N815 - nomes do contrato Senior
    codFil: int  # noqa: N815
    codTpt: str  # noqa: N815
    numTit: str  # noqa: N815
    codCli: int  # noqa: N815
    docIdeSac: str  # noqa: N815
    datEmi: date  # noqa: N815
    vctOri: date  # noqa: N815
    vlrOri: Decimal  # noqa: N815
    vlrAbe: Decimal  # noqa: N815
    sitTit: str = "AB"  # noqa: N815
    sitAnt: str = ""  # noqa: N815
    filNfv: int | None = None  # noqa: N815
    codSnf: str | None = None  # noqa: N815
    numNfv: int | None = None  # noqa: N815
    indExc: str = "N"  # noqa: N815
    # Controle de exportação simulado (E000CIX.SitIex): P, C ou S.
    export_state: str = "P"
    export_lot: int | None = None

    def to_xml(self) -> str:
        """Elemento ``contaReceber`` (datas DD/MM/YYYY; valores Double com ponto)."""
        fields_ = {
            "codEmp": self.codEmp,
            "codFil": self.codFil,
            "numTit": self.numTit,
            "codTpt": self.codTpt,
            "sitTit": self.sitTit,
            "sitAnt": self.sitAnt,
            "datEmi": self.datEmi.strftime("%d/%m/%Y"),
            "codCli": self.codCli,
            "docIdeSac": self.docIdeSac,
            "vctOri": self.vctOri.strftime("%d/%m/%Y"),
            "vlrOri": f"{self.vlrOri:.2f}",
            "vlrAbe": f"{self.vlrAbe:.2f}",
            "filNfv": self.filNfv,
            "codSnf": self.codSnf,
            "numNfv": self.numNfv,
            "indExc": self.indExc,
        }
        inner = "".join(
            f"<{k}>{escape(str(v))}</{k}>" for k, v in fields_.items() if v not in (None, "")
        )
        return f"<contaReceber>{inner}</contaReceber>"


@dataclass
class SeniorG5Simulator:
    """Estado e comportamento do simulador."""

    user: str = "usuario.teste"
    password: str = "senha.teste"
    titles: list[SimulatedTitle] = field(default_factory=list)
    customer_names: dict[tuple[str, str], str] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    _failures: list[str] = field(default_factory=list)
    _next_lot: int = 1000
    _export_all_cursor: int = 0

    # --- dados fictícios ------------------------------------------------------
    @classmethod
    def with_sample_data(
        cls, *, titles: int = 5, reference: date | None = None
    ) -> SeniorG5Simulator:
        """Empresa 1, filial 1, ``titles`` títulos de 3 clientes fictícios."""
        today = reference or date(2026, 1, 15)
        sim = cls()
        for n in range(1, 4):
            sim.customer_names[("1", str(n))] = f"Cliente Simulado {n} Ltda."
        for n in range(1, titles + 1):
            customer = (n - 1) % 3 + 1
            amount = Decimal(1000 * n).quantize(Decimal("0.01"))
            sim.titles.append(
                SimulatedTitle(
                    codEmp=1,
                    codFil=1,
                    codTpt="DP",
                    numTit=f"SIM{n:05d}",
                    codCli=customer,
                    docIdeSac=fake_cnpj(f"7777{customer:04d}0001"),
                    datEmi=today,
                    vctOri=today + timedelta(days=30 * n),
                    vlrOri=amount,
                    vlrAbe=amount,
                    filNfv=1,
                    codSnf="1",
                    numNfv=5000 + n,
                )
            )
        return sim

    def name_resolver(self) -> MappingCustomerNameResolver:
        """Resolvedor de razão social com o cadastro fictício."""
        return MappingCustomerNameResolver(dict(self.customer_names))

    def find(self, num_tit: str) -> SimulatedTitle:
        """Título pelo número."""
        return next(t for t in self.titles if t.numTit == num_tit)

    def change(self, num_tit: str, **values: object) -> SimulatedTitle:
        """Altera um título no "ERP" e gera pendência de exportação (SitIex = P)."""
        title = self.find(num_tit)
        if "sitTit" in values:
            title.sitAnt = title.sitTit
        for name, value in values.items():
            setattr(title, name, value)
        title.export_state = "P"
        return title

    # --- falhas simuladas -----------------------------------------------------
    def fail_next(self, *kinds: str) -> None:
        """Enfileira falhas: ``timeout``, ``connect``, ``http503``, ``http500``, ``fault``,
        ``service_error`` (tipoRetorno=-1) ou ``invalid_xml``."""
        self._failures.extend(kinds)

    # --- transporte -----------------------------------------------------------
    def transport(self) -> httpx.MockTransport:
        """Transporte HTTP para ``httpx`` / ``SeniorSoapClient``."""
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Processa um envelope SOAP e devolve a resposta simulada."""
        operation, payload = self._parse_request(request)
        self.calls.append(operation)
        if self._failures:
            return self._simulate_failure(self._failures.pop(0), operation, request)
        if (
            child_text(payload, "user") != self.user
            or child_text(payload, "password") != self.password
        ):
            return self._fault("Credenciais inválidas (resposta simulada)")
        params = next(iter(children(payload, "parameters")), None)
        if params is None:
            return self._fault("Parâmetros ausentes (resposta simulada)")
        handlers = {
            "Exportar": self._exportar,
            "ConsultarGeral": self._consultar_geral,
            "Confirmar": self._confirmar,
        }
        handler = handlers.get(operation)
        if handler is None:
            return self._fault(f"Operação {operation} não simulada")
        return handler(params)

    def _simulate_failure(
        self, failure: str, operation: str, request: httpx.Request
    ) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("simulado", request=request)
        if failure == "connect":
            raise httpx.ConnectError("simulado", request=request)
        if failure.startswith("http"):
            return httpx.Response(int(failure[4:]), text="simulado")
        if failure == "fault":
            return self._fault("Falha simulada do servidor")
        if failure == "invalid_xml":
            return httpx.Response(200, text="<nao-e-xml")
        return self._result(
            operation,
            "<tipoRetorno>-1</tipoRetorno>"
            "<mensagemRetorno>Erro simulado na solicitação</mensagemRetorno>"
            "<erros><mensagemErro>Erro simulado</mensagemErro></erros>",
        )

    @staticmethod
    def _parse_request(request: httpx.Request) -> tuple[str, Element]:
        root = ElementTree.fromstring(request.content)
        body = next(e for e in root.iter() if local_name(e.tag) == "Body")
        operation = body[0]
        return local_name(operation.tag), operation

    # --- operações ------------------------------------------------------------
    def _scope(self, params: Element) -> list[SimulatedTitle]:
        emp, fil = child_text(params, "codEmp"), child_text(params, "codFil")
        return [t for t in self.titles if str(t.codEmp) == emp and str(t.codFil) == fil]

    def _exportar(self, params: Element) -> httpx.Response:
        mode = child_text(params, "tipoIntegracao") or ""
        limit = int(child_text(params, "quantidadeRegistros") or 0) or DEFAULT_PAGE_LIMIT
        titles = self._scope(params)
        if tpt := child_text(params, "codTpt"):
            titles = [t for t in titles if t.codTpt == tpt]
        if mode == "E":
            number = child_text(params, "numtit")
            selected, finished = [t for t in titles if t.numTit == number], True
        elif mode == "A":
            pending = [t for t in titles if t.export_state == "P"]
            selected, finished = pending[:limit], len(pending) <= limit
        elif mode == "T":
            start = self._export_all_cursor
            selected = titles[start : start + limit]
            finished = start + limit >= len(titles)
            self._export_all_cursor = 0 if finished else start + limit
        else:
            return self._result(
                "Exportar",
                "<tipoRetorno>-1</tipoRetorno>"
                "<mensagemRetorno>tipoIntegracao inválido (simulado)</mensagemRetorno>"
                "<numeroLote>0</numeroLote><finalizaramRegistros>S</finalizaramRegistros>",
            )
        self._next_lot += 1
        for title in selected:
            title.export_state, title.export_lot = "C", self._next_lot
        body = (
            "<tipoRetorno>0</tipoRetorno>"
            f"<mensagemRetorno>{SIMULATOR_NOTICE}</mensagemRetorno>"
            f"<numeroLote>{self._next_lot}</numeroLote>"
            f"<finalizaramRegistros>{'S' if finished else 'N'}</finalizaramRegistros>"
            + "".join(t.to_xml() for t in selected)
        )
        return self._result("Exportar", body)

    def _consultar_geral(self, params: Element) -> httpx.Response:
        titles = self._scope(params)
        types = [
            (e.text or "").strip()
            for g in children(params, "codTpt")
            for e in children(g, "codTpt")
        ]
        customers = [
            (e.text or "").strip()
            for g in children(params, "codCli")
            for e in children(g, "codCli")
        ]
        if types:
            titles = [t for t in titles if t.codTpt in types]
        if customers:
            titles = [t for t in titles if str(t.codCli) in customers]
        offset = max(int(child_text(params, "indicePagina") or 1), 1)
        limit = int(child_text(params, "limitePagina") or 0) or DEFAULT_PAGE_LIMIT
        page = titles[offset - 1 : offset - 1 + limit]
        body = (
            "<tipoRetorno>0</tipoRetorno>"
            f"<mensagemRetorno>{SIMULATOR_NOTICE}</mensagemRetorno>"
            + "".join(t.to_xml() for t in page)
        )
        return self._result("ConsultarGeral", body)

    def _confirmar(self, params: Element) -> httpx.Response:
        lote = next(iter(children(params, "lote")), None)
        number = child_text(lote, "numLot") if lote is not None else None
        for title in self.titles:
            if title.export_state == "C" and str(title.export_lot) == number:
                title.export_state = "S"
        return self._result(
            "Confirmar",
            f"<tipoRetorno>0</tipoRetorno><mensagemRetorno>{SIMULATOR_NOTICE}</mensagemRetorno>",
        )

    # --- respostas ------------------------------------------------------------
    @staticmethod
    def _envelope(content: str) -> str:
        return (
            '<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/">'
            f"<S:Body>{content}</S:Body></S:Envelope>"
        )

    def _result(self, operation: str, inner: str) -> httpx.Response:
        content = (
            f'<ns2:{operation}Response xmlns:ns2="urn:simulador-senior">'
            f"<result>{inner}<erroExecucao/></result></ns2:{operation}Response>"
        )
        return httpx.Response(200, text=self._envelope(content))

    def _fault(self, message: str) -> httpx.Response:
        content = (
            "<S:Fault><faultcode>S:Server</faultcode>"
            f"<faultstring>{escape(message)}</faultstring></S:Fault>"
        )
        return httpx.Response(500, text=self._envelope(content))
