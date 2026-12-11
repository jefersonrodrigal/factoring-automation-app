"""Exceções de domínio da integração financeira."""

from factoring_automation.domain.exceptions.base import DomainError


class PermissionDeniedError(DomainError):
    """Usuário sem permissão para a operação."""


class ImportInProgressError(DomainError):
    """Já existe uma importação em andamento para o mesmo escopo."""


class AlreadyImportedError(DomainError):
    """Arquivo já importado com sucesso; use reprocessamento explícito."""

    def __init__(self, file_sha256: str, previous_run_id: object) -> None:
        super().__init__(
            f"Arquivo (sha256={file_sha256[:12]}…) já importado na execução {previous_run_id}. "
            "Para reprocessar, solicite reprocessamento explícito."
        )
        self.file_sha256 = file_sha256
        self.previous_run_id = previous_run_id


class MissingReferenceDataError(DomainError):
    """Dado cadastral necessário para importar o título não está disponível."""


class UnknownCompanyError(MissingReferenceDataError):
    """Código de empresa do ERP sem empresa local correspondente."""


class MissingCustomerNameError(MissingReferenceDataError):
    """Cliente novo sem razão social (obrigatória para o cadastro)."""


class ErpIntegrationError(DomainError):
    """Falha ao obter dados do ERP (comunicação, indisponibilidade ou erro do serviço).

    Contrato comum dos conectores: o serviço de importação encerra a execução como
    ``failed`` sem avançar checkpoint nem confirmar lotes.
    """


class ErpUnavailableError(ErpIntegrationError):
    """ERP indisponível ou sem resposta após as retentativas."""


class ErpServiceError(ErpIntegrationError):
    """O serviço do ERP respondeu com erro (SOAP Fault, tipoRetorno=-1, erroExecucao)."""


class InvalidImportFileError(DomainError):
    """Arquivo rejeitado (extensão, tamanho, conteúdo ou cabeçalhos)."""
