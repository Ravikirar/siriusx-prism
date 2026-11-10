"""Release configuration/health are metadata-only; frozen request policy is unchanged."""
from pathlib import Path
import logging
import json
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import __version__
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.runtime import create_runtime_app
from siriusx_optimizer.runtime_config import ConfigurationError, RuntimeConfig
from siriusx_optimizer.operational_logging import MetadataFormatter

REGISTRY = Path(__file__).resolve().parents[1] / "config/example-registry.json"


def env(**changes):
    return {"SIRIUSX_REGISTRY_PATH": str(REGISTRY), "SIRIUSX_DASHBOARD_ENABLED": "false",
        "SIRIUSX_WORKER_WARM_POOL": "2"} | changes


@pytest.mark.parametrize("setting,value", [
    ("SIRIUSX_PRIVACY_STATUS", "allow"), ("SIRIUSX_ALLOWED_ROUTES", '["*"]'),
    ("SIRIUSX_ALLOWED_ROUTES", '[["TEST","MODEL"],["TEST","MODEL"]]'),
    ("SIRIUSX_ALLOWED_ROUTES", '[["TEST","秘密"]]'), ("SIRIUSX_WORKER_CONCURRENCY", "0"),
    ("SIRIUSX_WORKER_CONCURRENCY", "3"), ("SIRIUSX_WORKER_WARM_POOL", "1"),
    ("SIRIUSX_QUEUE_DEPTH", "257"), ("SIRIUSX_EXECUTION_TIMEOUT_MS", "NaN"),
    ("SIRIUSX_ANALYZER_MAX_MS", "-1"), ("SIRIUSX_TOTAL_OPTIMIZATION_MAX_MS", "0"),
    ("SIRIUSX_TELEMETRY_ENABLED", "yes"), ("SIRIUSX_DASHBOARD_ENABLED", "1"),
    ("SIRIUSX_ALLOW_MODEL_ROUTING", "TRUE"), ("SIRIUSX_BIND_HOST", "secret.invalid"),
    ("SIRIUSX_BIND_PORT", "65536"), ("SIRIUSX_LOG_LEVEL", "SECRET"),
    ("SIRIUSX_SHUTDOWN_SECONDS", "0"), ("SIRIUSX_REGISTRY_PATH", "")])
def test_invalid_environment_is_rejected_without_values(setting, value):
    with pytest.raises(ConfigurationError) as caught:
        RuntimeConfig.from_env(env(**{setting: value}))
    assert str(caught.value) == "CONFIGURATION_INVALID"
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


def test_unknown_registry_route_refuses_startup():
    config = RuntimeConfig.from_env(env(SIRIUSX_ALLOWED_ROUTES='[["TEST","UNKNOWN"]]'))
    with pytest.raises(ConfigurationError):
        config.services()


def test_telemetry_disabled_requires_no_destination_or_file(tmp_path):
    config = RuntimeConfig.from_env(env(SIRIUSX_TELEMETRY_DESTINATION=str(tmp_path / "unused.jsonl")))
    assert config.telemetry_destination is None
    config.services()
    assert not (tmp_path / "unused.jsonl").exists()


def test_enabled_telemetry_refuses_missing_destination():
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_env(env(SIRIUSX_TELEMETRY_ENABLED="true"))


def test_health_readiness_tracks_startup_and_shutdown_without_configuration():
    app = create_runtime_app(RuntimeConfig.from_env(env()))
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "live"}
        assert client.get("/health/ready").json() == {"status": "ready"}
        identity = client.get("/version").json()
        assert identity["version"] == __version__
        assert str(REGISTRY) not in json.dumps(identity)
        assert client.get("/").status_code == 404
        # UNKNOWN privacy remains STOP even when readiness is operational.
        result = client.post("/v1/chat/completions", content=b"MALFORMED_SECRET")
        assert result.status_code == 403
        assert "SECRET" not in result.text
    assert app.state.initialized is False


def test_unconfigured_app_cannot_report_ready():
    with TestClient(create_app()) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503


@pytest.mark.parametrize("secret", ["Bearer TEST_ONLY_AUTH", "秘密_गुप्त_🔐", "Authorization: FAKE", "raw_tool_payload"])
def test_operational_formatter_never_formats_message_arguments_or_traceback(secret):
    record = logging.LogRecord(secret, logging.ERROR, secret, 1, "%s", (secret,), (RuntimeError, RuntimeError(secret), None))
    result = MetadataFormatter().format(record)
    assert secret not in result
    assert set(json.loads(result)) == {"timestamp_bucket", "component", "level", "event"}
