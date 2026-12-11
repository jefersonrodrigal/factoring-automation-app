"""Portas da integração financeira com ERP.

``ErpConnector`` é o contrato comum a todos os conectores (arquivo, Senior SOAP,
REST ou banco de dados, quando disponíveis/autorizados, e simulador): todos
entregam ``ParsedRecord`` no modelo financeiro interno.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from factoring_automation.domain.interfaces.repository import UnitOfWork

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from uuid import UUID

    from factoring_automation.domain.enums import ReceivableStatus
    from factoring_automation.domain.finance import (
        FinancialChange,
        FinancialTitle,
        ParsedRecord,
        RecordIssue,
        StoredTitle,
        TitleKey,
    )
    from factoring_automation.domain.finance.import_run import (
        Actor,
        ImportCounters,
        ImportOutcome,
        ImportRunInfo,
        ImportSource,
    )


class ErpConnector(Protocol):
    """Fonte de títulos de Contas a Receber (somente leitura no ERP)."""

    @property
    def source(self) -> ImportSource:
        """Descrição da origem (tipo, nome, escopo, hash do arquivo)."""
        ...

    def iter_records(self, checkpoint: str | None = None) -> Iterator[ParsedRecord]:
        """Lê e normaliza os registros. ``checkpoint`` retoma a partir do último ponto."""
        ...

    def next_checkpoint(self) -> str | None:
        """Checkpoint a gravar após o processamento bem-sucedido (``None`` = não usa)."""
        ...

    def acknowledge(self) -> None:
        """Confirma ao ERP o recebimento dos lotes lidos (quando aplicável)."""
        ...


class TitleStore(Protocol):
    """Persistência dos títulos sincronizados."""

    def get(self, key: TitleKey) -> StoredTitle | None:
        """Situação local do título."""
        ...

    def insert(
        self,
        title: FinancialTitle,
        *,
        status: ReceivableStatus,
        run_id: UUID,
        source: ImportSource,
    ) -> UUID:
        """Cria o título (e o cliente, se necessário). Pode lançar ``UnknownCompanyError``."""
        ...

    def update(
        self,
        title: FinancialTitle,
        *,
        status: ReceivableStatus,
        change: FinancialChange | None,
        run_id: UUID,
        source: ImportSource,
    ) -> None:
        """Atualiza o título e registra a alteração financeira, se houver."""
        ...


class ImportRunStore(Protocol):
    """Histórico das importações e sincronizações."""

    def start(self, source: ImportSource, actor: Actor, reprocess_of: UUID | None) -> UUID:
        """Abre o registro da execução."""
        ...

    def find_successful_by_hash(self, sha256: str) -> UUID | None:
        """Execução anterior concluída para o mesmo arquivo."""
        ...

    def add_issues(self, run_id: UUID, issues: Sequence[RecordIssue]) -> None:
        """Registra inconsistências por linha/título."""
        ...

    def finish(
        self,
        run_id: UUID,
        *,
        outcome: ImportOutcome,
        counters: ImportCounters,
        checkpoint: str | None,
        error_message: str | None,
    ) -> None:
        """Encerra a execução com os contadores finais."""
        ...

    def get_info(self, run_id: UUID) -> ImportRunInfo:
        """Dados da execução para relatório."""
        ...

    def list_issues(self, run_id: UUID) -> Sequence[RecordIssue]:
        """Inconsistências da execução, na ordem de registro."""
        ...


class ImportLockStore(Protocol):
    """Proteção contra importações simultâneas no mesmo escopo."""

    def acquire(self, name: str, owner: str, ttl_seconds: int) -> bool:
        """Obtém o bloqueio; ``False`` se outro processo o detém e não expirou."""
        ...

    def release(self, name: str, owner: str) -> None:
        """Libera o bloqueio do dono informado."""
        ...


class CheckpointStore(Protocol):
    """Ponto de retomada de sincronizações incrementais."""

    def get(self, scope: str) -> str | None:
        """Último checkpoint gravado."""
        ...

    def save(self, scope: str, value: str, run_id: UUID) -> None:
        """Grava o checkpoint após sucesso."""
        ...


class FinancialImportUnitOfWork(UnitOfWork, Protocol):
    """Transação da importação financeira."""

    @property
    def titles(self) -> TitleStore:
        """Títulos sincronizados."""
        ...

    @property
    def import_runs(self) -> ImportRunStore:
        """Histórico de execuções."""
        ...

    @property
    def import_locks(self) -> ImportLockStore:
        """Bloqueios de concorrência."""
        ...

    @property
    def checkpoints(self) -> CheckpointStore:
        """Checkpoints de sincronização."""
        ...
