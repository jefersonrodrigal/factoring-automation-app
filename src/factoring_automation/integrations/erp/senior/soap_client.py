"""Cliente SOAP/XML mínimo para os web services Senior G5/G6.

- Envelope no formato documentado: ``user``, ``password``, ``encryption``, ``parameters``.
- Timeout, retentativas controladas (backoff exponencial) apenas para falhas transitórias.
- Respostas analisadas com ``defusedxml`` (proteção contra XXE/billion laughs).
- Logs **sem** credenciais nem conteúdo financeiro: apenas operação, URL, tentativa e tempo.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape

import httpx
from defusedxml import ElementTree

from factoring_automation.core.logger import get_logger
from factoring_automation.domain.exceptions import ErpServiceError, ErpUnavailableError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from xml.etree.ElementTree import Element

    from factoring_automation.integrations.erp.senior.config import SeniorSoapConfig

logger = get_logger(__name__)

SOAP_ENV_NS = "http://schemas.xmlsoap.org/soap/envelope/"
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
# Parâmetros: lista de (nome, valor); valor pode ser escalar, lista (repetição) ou
# outra lista de pares (grupo aninhado).
Params = list[tuple[str, Any]]


def local_name(tag: str) -> str:
    """Nome do elemento sem namespace."""
    return tag.rsplit("}", 1)[-1]


def child_text(element: Element, name: str) -> str | None:
    """Texto do primeiro filho direto com o nome local informado."""
    for child in element:
        if local_name(child.tag) == name:
            return (child.text or "").strip()
    return None


def children(element: Element, name: str) -> list[Element]:
    """Filhos diretos com o nome local informado."""
    return [child for child in element if local_name(child.tag) == name]


def element_to_dict(element: Element) -> dict[str, str]:
    """Campos simples (folhas) de um elemento como ``nome -> texto``."""
    return {local_name(c.tag): (c.text or "").strip() for c in element if len(c) == 0}


def _render(params: Iterable[tuple[str, Any]]) -> str:
    parts: list[str] = []
    for name, value in params:
        if value is None:
            continue
        if isinstance(value, list) and value and isinstance(value[0], tuple):
            parts.append(f"<{name}>{_render(value)}</{name}>")
        elif isinstance(value, list):
            parts.extend(f"<{name}>{escape(str(v))}</{name}>" for v in value)
        else:
            parts.append(f"<{name}>{escape(str(value))}</{name}>")
    return "".join(parts)


class SeniorSoapClient:
    """Executa operações síncronas dos web services Senior (somente leitura nesta etapa)."""

    def __init__(
        self,
        config: SeniorSoapConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._sleep = sleep
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(config.timeout_seconds),
            verify=config.verify_tls,
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

    def close(self) -> None:
        """Fecha as conexões HTTP."""
        self._http.close()

    def build_envelope(self, operation: str, parameters: Params) -> str:
        """Envelope SOAP da operação (contém credenciais: nunca registrar em log)."""
        cfg = self.config
        body = (
            f"<user>{escape(cfg.user)}</user>"
            f"<password>{escape(cfg.password)}</password>"
            f"<encryption>{cfg.encryption}</encryption>"
            f"<parameters>{_render(parameters)}</parameters>"
        )
        return (
            f'<soapenv:Envelope xmlns:soapenv="{SOAP_ENV_NS}" xmlns:ser="{escape(cfg.namespace)}">'
            f"<soapenv:Header/><soapenv:Body><ser:{operation}>{body}</ser:{operation}>"
            "</soapenv:Body></soapenv:Envelope>"
        )

    def call(self, service: str, operation: str, parameters: Params) -> Element:
        """Chama a operação e retorna o elemento ``result`` da resposta.

        Raises:
            ErpUnavailableError: timeout, falha de conexão ou HTTP transitório após
                ``max_retries`` retentativas.
            ErpServiceError: SOAP Fault, HTTP não transitório, XML inválido,
                ``tipoRetorno=-1`` ou ``erroExecucao`` preenchido.
        """
        url = self.config.service_url(service)
        envelope = self.build_envelope(operation, parameters)
        attempts = self.config.max_retries + 1
        for attempt in range(1, attempts + 1):
            started = time.monotonic()
            try:
                response = self._http.post(url, content=envelope.encode("utf-8"))
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                reason = f"{type(exc).__name__}"
            else:
                elapsed = time.monotonic() - started
                logger.info(
                    "Senior %s.%s HTTP %s em %.2fs (tentativa %s/%s)",
                    service,
                    operation,
                    response.status_code,
                    elapsed,
                    attempt,
                    attempts,
                )
                if response.status_code not in RETRYABLE_STATUS or self._is_fault(response):
                    return self._parse(response, service, operation)
                reason = f"HTTP {response.status_code}"
            if attempt == attempts:
                raise ErpUnavailableError(
                    f"Senior {service}.{operation} indisponível após {attempts} tentativa(s): "
                    f"{reason}."
                )
            delay = self.config.retry_backoff_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Senior %s.%s falhou (%s); nova tentativa em %.1fs.",
                service,
                operation,
                reason,
                delay,
            )
            self._sleep(delay)
        raise AssertionError("inalcançável")  # pragma: no cover

    @staticmethod
    def _is_fault(response: httpx.Response) -> bool:
        """SOAP Fault (geralmente HTTP 500) é erro do serviço: não deve ser repetido."""
        try:
            root = ElementTree.fromstring(response.content)
        except ElementTree.ParseError:
            return False
        return any(local_name(e.tag) == "Fault" for e in root.iter())

    @staticmethod
    def _parse(response: httpx.Response, service: str, operation: str) -> Element:
        try:
            root = ElementTree.fromstring(response.content)
        except ElementTree.ParseError as exc:
            raise ErpServiceError(f"Resposta inválida de {service}.{operation}: {exc}") from exc
        body = next((e for e in root.iter() if local_name(e.tag) == "Body"), None)
        if body is None:
            raise ErpServiceError(f"Resposta de {service}.{operation} sem SOAP Body.")
        fault = next((e for e in body if local_name(e.tag) == "Fault"), None)
        if fault is not None:
            message = child_text(fault, "faultstring") or "SOAP Fault"
            raise ErpServiceError(f"{service}.{operation}: {message}")
        if response.status_code >= 400:  # noqa: PLR2004
            raise ErpServiceError(f"{service}.{operation}: HTTP {response.status_code}.")
        result = next((e for e in body.iter() if local_name(e.tag) == "result"), None)
        if result is None:
            raise ErpServiceError(f"Resposta de {service}.{operation} sem elemento 'result'.")
        execution_error = child_text(result, "erroExecucao")
        if execution_error:
            raise ErpServiceError(f"{service}.{operation}: {execution_error}")
        if child_text(result, "tipoRetorno") == "-1":
            messages = [
                (m.text or "").strip()
                for erros in children(result, "erros")
                for m in erros.iter()
                if local_name(m.tag) == "mensagemErro"
            ]
            detail = "; ".join(filter(None, [child_text(result, "mensagemRetorno"), *messages]))
            raise ErpServiceError(f"{service}.{operation}: {detail or 'erro na solicitação'}")
        return result
