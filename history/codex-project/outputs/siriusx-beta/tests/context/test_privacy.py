import json
import logging
import pytest
from siriusx_optimizer import InMemoryTelemetrySink, JSONLineMetadataSink, TelemetryRejected
from siriusx_optimizer.context import ContextError, build_context_plan


def test_raw_plan_is_not_telemetry_and_metadata_cannot_reproduce_secrets(tmp_path, caplog, capsys):
    secret = "SYNTHETIC_SECRET_秘密_गुप्त_🔐"
    request = {"messages": [{"role": "user", "content": f"Plan {secret}.\nMust not disclose {secret}.\nSecret is {secret}."}],
        "api_key": "SYNTHETIC_FAKE_API_KEY", "authorization": "Bearer SYNTHETIC_AUTH"}
    with caplog.at_level(logging.DEBUG):
        plan = build_context_plan(request)
    exported = repr(plan) + plan.opportunities.to_json() + caplog.text + str(capsys.readouterr())
    assert secret not in exported and json.dumps(secret)[1:-1] not in exported
    assert "SYNTHETIC_FAKE_API_KEY" not in exported and "SYNTHETIC_AUTH" not in exported
    assert plan.active_state.objective.text.startswith("Plan ")  # Raw state is explicit and caller-owned.
    for sink in (InMemoryTelemetrySink(), JSONLineMetadataSink(tmp_path / "metadata.jsonl")):
        with pytest.raises(TelemetryRejected):
            sink.write(plan)
    assert not (tmp_path / "metadata.jsonl").exists()


def test_tokenizer_failure_discards_raw_exception_chain(caplog):
    secret = "SYNTHETIC_TOKENIZER_SECRET_गुप्त"
    class Broken:
        def count(self, text):
            raise RuntimeError(text + secret)
    with pytest.raises(ContextError) as error:
        build_context_plan({"messages": [{"role": "user", "content": secret}]}, token_counter=Broken())
    assert secret not in str(error.value) + caplog.text and error.value.__context__ is None
    frame = error.value.__traceback__
    while frame:
        if frame.tb_frame.f_code.co_name == "build_context_plan":
            assert "request" not in frame.tb_frame.f_locals and "token_counter" not in frame.tb_frame.f_locals
        assert frame.tb_frame.f_code.co_name not in {"_build", "count"}
        frame = frame.tb_next


def test_multiple_calls_have_no_retained_content_or_correlated_content_hashes():
    request = {"messages": [{"role": "user", "content": "Draft a report."}]}
    first, second = build_context_plan(request), build_context_plan(request)
    assert first.units[0].source_reference != second.units[0].source_reference
    assert first.units[0].source_reference.version == second.units[0].source_reference.version == 4
    assert first.opportunities == second.opportunities
