"""Importação/sincronização de Contas a Receber e consulta de relatórios.

Uso:
    uv run python scripts/import_receivables.py --user operador file caminho/titulos.csv
    uv run python scripts/import_receivables.py --user operador file titulos.xlsx --reprocess
    uv run python scripts/import_receivables.py --user operador senior --company 1 --branch 1
    uv run python scripts/import_receivables.py --user operador simulator   # somente dev/homolog
    uv run python scripts/import_receivables.py --user operador report <id> --format csv
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

from factoring_automation.application.use_cases.import_receivables import (
    ImportOptions,
    ImportReceivablesService,
)
from factoring_automation.core.bootstrap import bootstrap
from factoring_automation.core.exceptions import FactoringAutomationError
from factoring_automation.domain.exceptions import DomainError
from factoring_automation.domain.finance.import_run import Actor, SourceType
from factoring_automation.infrastructure.persistence import Database
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from factoring_automation.integrations.erp.file import FileErpConnector
from factoring_automation.integrations.erp.senior.connector import (
    SeniorReadMode,
    SeniorSoapConnector,
)
from factoring_automation.integrations.erp.senior.factory import (
    ensure_simulator_allowed,
    senior_config_from_settings,
)
from factoring_automation.integrations.erp.senior.simulator import SeniorG5Simulator
from factoring_automation.integrations.erp.senior.soap_client import SeniorSoapClient
from factoring_automation.presentation.reports.import_report import (
    issues_to_csv,
    report_to_json,
    report_to_text,
)

RENDERERS = {"text": report_to_text, "json": report_to_json, "csv": issues_to_csv}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Importação de títulos do ERP (CRE).")
    parser.add_argument("--user", required=True, help="login do usuário (perfil admin/operator)")
    parser.add_argument("--format", choices=sorted(RENDERERS), default="text")
    parser.add_argument("--env-file", default=".env", help="arquivo .env do ambiente")
    sub = parser.add_subparsers(dest="command", required=True)
    file_cmd = sub.add_parser("file", help="importa arquivo .csv ou .xlsx")
    file_cmd.add_argument("path", type=Path)
    file_cmd.add_argument(
        "--reprocess", action="store_true", help="reprocessa arquivo já importado"
    )
    for name in ("senior", "simulator"):
        cmd = sub.add_parser(name, help=f"sincroniza via {name}")
        cmd.add_argument("--company", type=int, default=1, help="codEmp")
        cmd.add_argument("--branch", type=int, default=1, help="codFil")
        cmd.add_argument(
            "--mode", choices=[m.name.lower() for m in SeniorReadMode], default="export_changed"
        )
    report = sub.add_parser("report", help="exibe o relatório de uma execução")
    report.add_argument("run_id", type=uuid.UUID)
    return parser


def main() -> int:
    """Ponto de entrada."""
    args = _parser().parse_args()
    context = bootstrap(env_file=args.env_file)
    settings = context.settings
    database = Database.from_settings(settings)
    service = ImportReceivablesService(
        lambda: SqlAlchemyUnitOfWork(database.session_factory),
        ImportOptions(
            chunk_size=settings.import_chunk_size,
            lock_ttl_seconds=settings.import_lock_ttl_seconds,
            reprocess=getattr(args, "reprocess", False),
        ),
    )
    try:
        with SqlAlchemyUnitOfWork(database.session_factory) as uow:
            user = uow.users.get_by_username(args.user)
            if user is None or not user.is_active:
                print(f"Usuário {args.user!r} inexistente ou inativo.", file=sys.stderr)
                return 2
            actor = Actor(role=user.role, user_id=user.id)

        if args.command == "report":
            report = service.load_report(args.run_id)
        elif args.command == "file":
            connector = FileErpConnector(args.path, max_bytes=settings.import_max_file_bytes)
            report = service.run(connector, actor)
        else:
            mode = SeniorReadMode[args.mode.upper()]
            if args.command == "simulator":
                ensure_simulator_allowed(settings)
                simulator = SeniorG5Simulator.with_sample_data()
                from factoring_automation.integrations.erp.senior.config import (  # noqa: PLC0415
                    SeniorSoapConfig,
                )

                config = SeniorSoapConfig(
                    base_url="https://simulador.invalid",
                    user=simulator.user,
                    password=simulator.password,
                    system_id="SIMULADOR",
                )
                client = SeniorSoapClient(config, transport=simulator.transport())
                names = simulator.name_resolver()
                source_type = SourceType.SIMULATOR
            else:
                client = SeniorSoapClient(senior_config_from_settings(settings))
                names, source_type = None, SourceType.SENIOR_SOAP
            try:
                connector_soap = SeniorSoapConnector(
                    client,
                    company_code=args.company,
                    branch_code=args.branch,
                    mode=mode,
                    customer_names=names,
                    source_type=source_type,
                )
                report = service.run(connector_soap, actor)
            finally:
                client.close()
    except (DomainError, FactoringAutomationError) as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1
    finally:
        database.dispose()

    print(RENDERERS[args.format](report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
