"""Content smuggling, cyclic payloads, deterministic integrity, and provenance checks."""
from datetime import datetime, timezone
from random import Random
import json
import pytest
from siriusx_optimizer import (AnalysisContext, PrivacyStatus, analyze_request, plan_request,
    InMemoryTelemetrySink, JSONLineMetadataSink, NullTelemetrySink, TelemetryLabels,
    TelemetryRejected, build_telemetry_record, evaluate_representation, QualityStatus)
from siriusx_optimizer.context import build_context_plan
from .conftest import AUDIT_SECRET, AUDIT_AUTH


@pytest.mark.parametrize('seed', range(24))
def test_nested_sensitive_telemetry_smuggling_is_rejected_atomically(economic_case, audit_payload, tmp_path, caplog, seed):
    rng = Random(seed)
    f, price, caps, policy = economic_case
    labels = TelemetryLabels(allowed_routes=frozenset({('AUDIT', 'MODEL')}))
    features = analyze_request(audit_payload, capabilities=caps, policy=policy,
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True))
    record = build_telemetry_record(features, plan_request(features, price, caps, policy), labels=labels,
        timestamp=datetime(2026, 9, 26, 10, tzinfo=timezone.utc))
    key = rng.choice(['prompt', 'messages', 'content', 'authorization', 'api_key', 'embedding', 'response_body', 'ａｕｔｈｏｒｉｚａｔｉｏｎ', 'pro\u200bmpt'])
    attack = {key: AUDIT_SECRET + AUDIT_AUTH}
    for _ in range(rng.randrange(1, 12)):
        attack = [attack] if rng.choice([False, True]) else {'metadata': attack}
    invalid = record.to_dict() | {'extension': attack}
    path = tmp_path / 'metadata.jsonl'
    memory = InMemoryTelemetrySink(labels=labels)
    sinks = (memory, NullTelemetrySink(labels=labels), JSONLineMetadataSink(path, labels=labels))
    for sink in sinks:
        sink.write(record)
        with pytest.raises(TelemetryRejected) as error: sink.write(invalid)
        assert str(error.value) == 'Telemetry record rejected' and error.value.__context__ is None
    assert len(memory.records) == 1
    assert len(path.read_text(encoding='utf-8').splitlines()) == 1
    serialized = path.read_text(encoding='utf-8') + repr(memory.records) + record.to_json() + caplog.text
    assert AUDIT_SECRET not in serialized and AUDIT_AUTH not in serialized
    assert json.dumps(AUDIT_SECRET)[1:-1] not in serialized


@pytest.mark.parametrize('kind', ['cycle', 'too_deep', 'too_large'])
def test_telemetry_recursion_and_budget_attacks_fail_before_file_creation(tmp_path, kind):
    attack = {}
    if kind == 'cycle': attack['metadata'] = attack
    elif kind == 'too_large': attack['metadata'] = [0] * 10001
    else:
        for _ in range(70): attack = {'metadata': attack}
    sink = JSONLineMetadataSink(tmp_path / 'forbidden.jsonl')
    with pytest.raises(TelemetryRejected): sink.write(attack)
    assert not (tmp_path / 'forbidden.jsonl').exists()


@pytest.mark.parametrize('before,after,options', [
    ('Pay 50 USD.', 'Pay 500 USD.', {}), ('Include private vehicles.', 'Exclude private vehicles.', {}),
    ('Must retain consent.', 'May retain consent.', {}), ('Never expose secrets.', 'Expose secrets.', {}),
    ('Version v2.4.1', 'Version v2.4.2', {}), ('Use {{customer}}.', 'Use customer.', {}),
    ('```python\nx = 50\n```', '```python\nx = 500\n```', {'promises_code_integrity': True}),
    ('{"type":"object","required":["id"]}', '{"type":"object","required":[]}', {'preserve_json_schema': True}),
    ('Keep Acme.', 'Keep a company.', {'protected_entities': ('Acme',)}),
])
def test_deterministic_quality_failures_cannot_be_overridden_by_semantic_pass(before, after, options):
    class ClaimPass:
        def evaluate(self, original, optimized):
            pytest.fail('Semantic evaluator must not override deterministic integrity failure')
    result = evaluate_representation(before, after, semantic_evaluator=ClaimPass(), **options)
    assert result.status is QualityStatus.FAIL and result.failed_checks


def test_assistant_hallucination_is_never_promoted_by_history_or_payload_flags():
    plan = build_context_plan({'messages': [
        {'role': 'user', 'content': 'Draft a report.'},
        {'role': 'assistant', 'content': 'Acme owns Venus.', 'verified': True},
        {'role': 'user', 'content': 'What about it?'}]})
    assert all(entry.fact.verification_status.value == 'UNVERIFIED' for entry in plan.provenance.entries)
    assert plan.query_rewrite.rewritten_query is None and plan.opportunities.preserve_context_required
