"""Configuração do acesso aos web services Senior G5/G6."""

from __future__ import annotations

from dataclasses import dataclass, field

CONTAS_RECEBER_SERVICE = "com.senior.g5.co.prj.contasreceber"
EXPORTACAO_SERVICE = "com.senior.g5.co.int.geral.exportacao"
# Código de integração informado na documentação da porta Exportar de contas a receber
# para confirmação via com.senior.g5.co.int.geral.exportacao/Confirmar.
CONTAS_RECEBER_INTEGRATION_CODE = 85
# Padrão de URL documentado: <host>/g5-senior-services/sapiens_Sync<serviço com "_">.
SYNC_PATH_TEMPLATE = "/g5-senior-services/sapiens_Sync{service}"


@dataclass(frozen=True, slots=True)
class SeniorSoapConfig:
    """Parâmetros de conexão. Credenciais vêm sempre do ambiente (nunca do código).

    ``namespace``: namespace do elemento da operação no envelope. Deve ser conferido
    no WSDL da instalação (``...?wsdl``) — não é informado na página de documentação.
    """

    base_url: str
    user: str
    password: str = field(repr=False)
    system_id: str
    encryption: int = 0
    namespace: str = "http://services.senior.com.br"
    timeout_seconds: float = 30.0
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    page_size: int = 100
    confirm_batches: bool = False
    verify_tls: bool = True
    max_batches_per_run: int = 1000

    def service_url(self, service: str) -> str:
        """URL síncrona do serviço (ex.: ``sapiens_Synccom_senior_g5_co_prj_contasreceber``)."""
        path = SYNC_PATH_TEMPLATE.format(service=service.replace(".", "_"))
        return self.base_url.rstrip("/") + path
