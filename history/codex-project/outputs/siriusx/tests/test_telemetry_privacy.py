"""Synthetic secrets are upstream fixtures, never accepted sink records."""
from dataclasses import replace
from datetime import datetime, timezone
import builtins
import json
import logging
from pathlib import Path

import pytest

from siriusx_optimizer import (AnalysisContext, InMemoryTelemetrySink, JSONLineMetadataSink,
    NullTelemetrySink, PrivacyStatus, TelemetryLabels, TelemetryRecord, TelemetryRejected,
    TelemetrySinkError, analyze_request, build_telemetry_record, plan_request, reject_sensitive_fields)
from test_strategy_matrix import caps, features, policy, prices
from test_telemetry import labels, record, TIMESTAMP

SECRETS = ["SYNTHETIC_PROMPT_SECRET_83742", "sk-SYNTHETIC_API_KEY_72649",
    "गोपनीय_पासवर्ड_९८७६५", "🔐private_emoji_secret_😈", "SYNTHETIC_OUTPUT_SECRET_92834"]
KEYS = ["prompt", "messages", "content", "authorization", "api_key", "secret", "embedding", "output",
    "response_body", "Authorization", "API-Key", "raw_prompt_text", "cookies", "uploaded_documents",
    "url", "full_url", "embedding_vectors", "semantic_fingerprint", "prompt_hash", "stack_trace",
    "traceback", "ａｕｔｈｏｒｉｚａｔｉｏｎ", "pro\u200bmpt"]


def test_upstream_prompt_keys_outputs_and_unicode_never_enter_telemetry(tmp_path, caplog, capsys):
    payload = {"api_key": SECRETS[1], "headers": {"Authorization": "Bearer " + SECRETS[1]},
        "messages": [{"role": "system", "content": SECRETS[0]},
            {"role": "user", "content": SECRETS[2] + SECRETS[3]},
            {"role": "assistant", "content": SECRETS[4]}],
        "retrieved_documents": [{"content": SECRETS[0]}] * 2}
    f = analyze_request(payload, capabilities=caps(), policy=policy(),
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True))
    decision = plan_request(f, prices(), caps(), policy())
    r = build_telemetry_record(f, decision, labels=labels(), timestamp=TIMESTAMP)
    path = tmp_path / "metadata.jsonl"
    memory = InMemoryTelemetrySink(labels=labels())
    memory.write(r)
    JSONLineMetadataSink(path, labels=labels()).write(r)
    captures = capsys.readouterr()
    serialized = r.to_json() + path.read_text(encoding="utf-8") + repr(memory.records) + caplog.text + captures.out + captures.err
    for secret in SECRETS:
        assert secret not in serialized
        assert json.dumps(secret, ensure_ascii=True)[1:-1] not in serialized
    assert not caplog.records and captures.out == "" and captures.err == ""


@pytest.mark.parametrize("key", KEYS)
def test_forbidden_keys_reject_at_every_nesting_level(key):
    for payload in ({key: SECRETS[0]}, {"metrics": {key: SECRETS[2]}},
                    {"metrics": [{"safe_count": 10}, {"nested": {key: SECRETS[1]}}]}):
        with pytest.raises(TelemetryRejected) as caught:
            reject_sensitive_fields(payload)
        assert all(secret not in str(caught.value) for secret in SECRETS)
        assert key not in str(caught.value)
        assert caught.value.__context__ is None and caught.value.__cause__ is None


@pytest.mark.parametrize("sink_type", ["null", "memory", "json"])
@pytest.mark.parametrize("key", ["prompt", "messages", "authorization", "api_key", "embedding", "response_body"])
def test_rejected_writes_are_atomic_and_never_silently_sanitized(sink_type, key, tmp_path, caplog, capsys):
    path = tmp_path / "metadata.jsonl"
    sink = NullTelemetrySink(labels=labels()) if sink_type == "null" else InMemoryTelemetrySink(labels=labels()) if sink_type == "memory" else JSONLineMetadataSink(path, labels=labels())
    r = record()
    sink.write(r)
    before = path.read_bytes() if path.exists() else None
    malformed = r.to_dict() | {"extra_metrics": [{"debug": {key: SECRETS[2]}}]}
    with pytest.raises(TelemetryRejected) as caught:
        sink.write(malformed)
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert all(secret not in str(caught.value) for secret in SECRETS)
    if sink_type == "memory":
        assert len(sink.records) == 1
    if before is not None:
        assert path.read_bytes() == before
    assert not caplog.records
    captures = capsys.readouterr()
    assert captures.out == "" and captures.err == ""


def test_rejection_occurs_before_opening_or_creating_any_file(tmp_path, monkeypatch):
    path = tmp_path / "must-not-exist.jsonl"
    sink = JSONLineMetadataSink(path, labels=labels())
    def forbidden(*args, **kwargs):
        pytest.fail("Sensitive record reached filesystem")
    monkeypatch.setattr(Path, "open", forbidden)
    with pytest.raises(TelemetryRejected):
        sink.write({"prompt": SECRETS[0]})
    assert not path.exists()


def test_unknown_metadata_fields_are_rejected_even_if_guard_has_no_sensitive_name():
    for payload in (record().to_dict() | {"debug": SECRETS[0]}, record().to_dict() | {"notes": SECRETS[2]}):
        with pytest.raises(TelemetryRejected):
            TelemetryRecord.from_dict(payload, labels=labels())


@pytest.mark.parametrize("field", ["provider", "model", "optimizer_version", "planner_policy_version"])
@pytest.mark.parametrize("secret", SECRETS[:-1])
def test_allowed_field_names_cannot_smuggle_arbitrary_string_values(field, secret):
    with pytest.raises(TelemetryRejected) as caught:
        TelemetryRecord.from_dict(record().to_dict() | {field: secret}, labels=labels())
    assert secret not in str(caught.value)
    assert caught.value.__context__ is None


def test_full_urls_and_vectors_are_rejected_even_under_allowed_keys():
    for payload in (record().to_dict() | {"model": "https://private.example/path?token=" + SECRETS[1]},
                    record().to_dict() | {"estimated_cost_before": [0.1, 0.2, 0.3]},
                    record().to_dict() | {"model": {"embedding": [0.1, 0.2]}}):
        with pytest.raises(TelemetryRejected):
            TelemetryRecord.from_dict(payload, labels=labels())


def test_cyclic_and_overdeep_nested_payloads_are_rejected_safely():
    cyclic = {}
    cyclic["metrics"] = cyclic
    deep = {}
    cursor = deep
    for _ in range(70):
        child = {}
        cursor["metrics"] = child
        cursor = child
    for payload in (cyclic, deep):
        with pytest.raises(TelemetryRejected):
            reject_sensitive_fields(payload)


def test_from_json_rejects_unknown_fields_duplicate_keys_and_secret_errors():
    for serialized in (json.dumps(record().to_dict() | {"prompt": SECRETS[0]}),
        '{"model":"MODEL","model":"' + SECRETS[0] + '"}',
        "not-json " + SECRETS[2]):
        with pytest.raises(TelemetryRejected) as caught:
            TelemetryRecord.from_json(serialized, labels=labels())
        assert all(secret not in str(caught.value) for secret in SECRETS)
        assert caught.value.__context__ is None


def test_json_sink_refuses_preexisting_sensitive_data_without_rewriting(tmp_path):
    path = tmp_path / "untrusted-existing.jsonl"
    # Test-only adversarial fixture, created outside the telemetry sink.
    original = json.dumps({"prompt": SECRETS[0]}) + "\n"
    path.write_text(original, encoding="utf-8")
    sink = JSONLineMetadataSink(path, labels=labels())
    with pytest.raises(TelemetryRejected) as caught:
        sink.write(record())
    assert path.read_text(encoding="utf-8") == original
    assert SECRETS[0] not in str(caught.value)
    assert caught.value.__context__ is None


def test_storage_errors_never_echo_path_or_underlying_secret(tmp_path, monkeypatch, caplog):
    sink = JSONLineMetadataSink(tmp_path / (SECRETS[0] + ".jsonl"), labels=labels())
    def failure(*args, **kwargs):
        raise OSError(SECRETS[1] + SECRETS[2])
    monkeypatch.setattr(Path, "open", failure)
    with pytest.raises(TelemetrySinkError) as caught:
        sink.write(record())
    assert all(secret not in str(caught.value) for secret in SECRETS)
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert not caplog.records


def test_tampered_records_are_revalidated_and_not_retained(tmp_path):
    bad = record()
    object.__setattr__(bad, "model", SECRETS[0])
    for sink in (NullTelemetrySink(labels=labels()), InMemoryTelemetrySink(labels=labels()),
                 JSONLineMetadataSink(tmp_path / "tampered.jsonl", labels=labels())):
        with pytest.raises(TelemetryRejected):
            sink.write(bad)
    assert not (tmp_path / "tampered.jsonl").exists()
    with pytest.raises(TelemetryRejected):
        bad.to_json()


def test_no_logs_when_building_or_rejecting_records(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Telemetry attempted logging")
    monkeypatch.setattr(logging.Logger, "_log", forbidden)
    r = record()
    NullTelemetrySink(labels=labels()).write(r)
    with pytest.raises(TelemetryRejected):
        NullTelemetrySink(labels=labels()).write({"content": SECRETS[0]})


def test_builder_refuses_raw_payloads_and_observation_dictionaries():
    f = features()
    d = plan_request(f, prices(), caps(), policy())
    for raw_args in (({"messages": [SECRETS[0]]}, d, {}), (f, d, {"output": SECRETS[4]})):
        with pytest.raises(TelemetryRejected) as caught:
            build_telemetry_record(raw_args[0], raw_args[1], labels=labels(), timestamp=TIMESTAMP,
                observation=raw_args[2])
        assert all(secret not in str(caught.value) for secret in SECRETS)


def test_rejected_schema_and_sink_errors_discard_raw_input_frames():
    payload = record().to_dict() | {"prompt": SECRETS[0]}
    with pytest.raises(TelemetryRejected) as caught:
        InMemoryTelemetrySink(labels=labels()).write(payload)
    tb = caught.value.__traceback__
    while tb:
        if tb.tb_frame.f_code.co_name == "write":
            assert "record" not in tb.tb_frame.f_locals
        assert tb.tb_frame.f_code.co_name not in {"_scan", "_validate_metadata", "_validated_copy"}
        tb = tb.tb_next
