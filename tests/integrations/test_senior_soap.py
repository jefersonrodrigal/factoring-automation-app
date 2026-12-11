"""Cliente e conector Senior SOAP testados contra o simulador."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from factoring_automation.core.config import load_settings
from factoring_automation.core.exceptions import ConfigurationError
from factoring_automation.domain.exceptions import ErpServiceError, ErpUnavailableError
from factoring_automation.integrations.erp.senior.config import SeniorSoapConfig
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

if TYPE_CHECKING:
    from collections.abc import Callable

SECRET = "S3nh@<Secreta>&"


@pytest.fixture
def simulator() -> SeniorG5Simulator:
    sim = SeniorG5Simulator.with_sample_data(titles=5)
    sim.password = SECRET
    return sim


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def make_connector(
    simulator: SeniorG5Simulator, sleeps: list[float]
) -> Callable[..., SeniorSoapConnector]:
    def build(
        mode: SeniorReadMode = SeniorReadMode.EXPORT_CHANGED, **config: object
    ) -> SeniorSoapConnector:
        cfg = SeniorSoapConfig(
            base_url="https://erp.invalid",
            user=simulator.user,
            password=simulator.password,
            system_id="FACTORING",
            **{"page_size": 2, "retry_backoff_seconds": 0.5, **config},  # type: ignore[arg-type]
        )
        client = SeniorSoapClient(cfg, transport=simulator.transport(), sleep=sleeps.append)
        return SeniorSoapConnector(
            client,
            company_code=1,
            branch_code=1,
            mode=mode,
            customer_names=simulator.name_resolver(),
        )

    return build


def test_export_changed_reads_all_batches(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    connector = make_connector()
    records = list(connector.iter_records())

    assert len(records) == 5
    assert all(r.is_valid for r in records)
    assert simulator.calls == ["Exportar"] * 3
    assert len(connector.batch_numbers) == 3
    assert connector.next_checkpoint() == str(connector.batch_numbers[-1])
    assert records[0].location.reference == f"lote {connector.batch_numbers[0]}, item 1"
    assert records[0].title is not None
    assert records[0].title.customer_name == "Cliente Simulado 1 Ltda."


def test_confirmation_disabled_by_default(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    connector = make_connector()
    list(connector.iter_records())
    connector.acknowledge()
    assert "Confirmar" not in simulator.calls
    assert {t.export_state for t in simulator.titles} == {"C"}


def test_confirmation_enabled_confirms_each_batch(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    connector = make_connector(confirm_batches=True)
    list(connector.iter_records())
    connector.acknowledge()
    assert simulator.calls.count("Confirmar") == 3
    assert {t.export_state for t in simulator.titles} == {"S"}

    simulator.change("SIM00002", vlrAbe=simulator.find("SIM00002").vlrAbe / 2)
    changed = make_connector(confirm_batches=True)
    titles = [r.title for r in changed.iter_records()]
    assert [t.key.title_number for t in titles if t] == ["SIM00002"]


def test_export_all_paginates_by_batches(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    records = list(make_connector(SeniorReadMode.EXPORT_ALL).iter_records())
    assert len(records) == 5
    assert simulator.calls == ["Exportar"] * 3


def test_query_paginates_with_page_index(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    connector = make_connector(SeniorReadMode.QUERY)
    records = list(connector.iter_records())
    assert len(records) == 5
    assert simulator.calls == ["ConsultarGeral"] * 3
    assert connector.next_checkpoint() is None
    connector.acknowledge()  # consulta não confirma lotes
    assert "Confirmar" not in simulator.calls


def test_transient_failures_are_retried(
    make_connector: Callable[..., SeniorSoapConnector],
    simulator: SeniorG5Simulator,
    sleeps: list[float],
) -> None:
    simulator.fail_next("timeout", "http503", "connect")
    records = list(make_connector(page_size=10).iter_records())
    assert len(records) == 5
    assert sleeps == [0.5, 1.0, 2.0]  # backoff exponencial


def test_unavailable_after_retries(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    simulator.fail_next("timeout", "timeout", "timeout", "timeout")
    with pytest.raises(ErpUnavailableError, match="4 tentativa"):
        list(make_connector().iter_records())


@pytest.mark.parametrize("failure", ["fault", "service_error", "invalid_xml", "http400"])
def test_service_errors_are_not_retried(
    make_connector: Callable[..., SeniorSoapConnector],
    simulator: SeniorG5Simulator,
    failure: str,
) -> None:
    simulator.fail_next(failure)
    with pytest.raises(ErpServiceError):
        list(make_connector().iter_records())
    assert simulator.calls == ["Exportar"]


def test_wrong_credentials_return_service_error(
    make_connector: Callable[..., SeniorSoapConnector], simulator: SeniorG5Simulator
) -> None:
    connector = make_connector()
    simulator.password = "outra"
    with pytest.raises(ErpServiceError, match="Credenciais"):
        list(connector.iter_records())


def test_credentials_never_logged_and_are_escaped(
    make_connector: Callable[..., SeniorSoapConnector],
    simulator: SeniorG5Simulator,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    simulator.fail_next("http503")
    connector = make_connector()
    list(connector.iter_records())

    assert SECRET not in caplog.text
    assert "S3nh@" not in caplog.text
    assert SECRET not in repr(connector._config)
    envelope = SeniorSoapClient(connector._config).build_envelope("Exportar", [])
    assert "S3nh@&lt;Secreta&gt;&amp;" in envelope


def test_service_url_follows_documented_pattern() -> None:
    cfg = SeniorSoapConfig(base_url="https://erp.local/", user="u", password="p", system_id="X")
    assert cfg.service_url("com.senior.g5.co.prj.contasreceber") == (
        "https://erp.local/g5-senior-services/sapiens_Synccom_senior_g5_co_prj_contasreceber"
    )


def test_factory_requires_credentials_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigurationError, match="SENIOR_BASE_URL"):
        senior_config_from_settings(load_settings(env_file=None))

    monkeypatch.setenv("SENIOR_BASE_URL", "https://erp.local")
    monkeypatch.setenv("SENIOR_USER", "integracao")
    monkeypatch.setenv("SENIOR_PASSWORD", "segredo")
    monkeypatch.setenv("SENIOR_SYSTEM_ID", "FACTORING")
    monkeypatch.setenv("SENIOR_TIMEOUT_SECONDS", "12")
    config = senior_config_from_settings(load_settings(env_file=None))
    assert config.password == "segredo"
    assert config.timeout_seconds == 12
    assert "segredo" not in repr(config)


def test_production_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    ensure_simulator_allowed_settings = load_settings(env_file=None)
    with pytest.raises(ConfigurationError, match="produção"):
        ensure_simulator_allowed(ensure_simulator_allowed_settings)

    monkeypatch.setenv("SENIOR_BASE_URL", "http://erp.local")
    with pytest.raises(ConfigurationError, match="https"):
        load_settings(env_file=None)
    monkeypatch.setenv("SENIOR_BASE_URL", "https://erp.local")
    monkeypatch.setenv("SENIOR_VERIFY_TLS", "false")
    with pytest.raises(ConfigurationError, match="VERIFY_TLS"):
        load_settings(env_file=None)
