"""Flat metadata schemas and local sinks; no telemetry service or database."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json
from uuid import UUID, uuid4

import pytest

from siriusx_optimizer import (CacheImpact, FallbackAction, InMemoryTelemetrySink, JSONLineMetadataSink,
    NullTelemetrySink, PrivacyStatus, QualityStatus, Strategy, TelemetryLabels, TelemetryObservation,
    TelemetryRecord, TelemetryRejected, TelemetrySink, TelemetrySinkError, build_telemetry_record, plan_request)
from siriusx_optimizer.telemetry_schema import (DocumentCountBucket, LatencyBucket, PUBLIC_FIELDS,
    RatioBucket, TokenBucket, coarse_cost, document_bucket, latency_bucket, ratio_bucket,
    timestamp_bucket, token_bucket)
from test_strategy_matrix import candidate, caps, features, policy, prices

TIMESTAMP = datetime(2026, 9, 26, 3, 46, 27, 87654, tzinfo=timezone.utc)


def labels():
    return TelemetryLabels(allowed_routes=frozenset({("TEST", "MODEL"), ("OTHER", "CHEAPER")}))


def record(**overrides):
    f, p = features(), policy()
    decision = plan_request(f, prices(), caps(), p, (candidate(f, p),))
    result = build_telemetry_record(f, decision, labels=labels(), timestamp=TIMESTAMP,
        observation=TelemetryObservation(optimized_input_tokens=20000, observed_latency_ms=275,
            added_latency_ms=25, cache_used=False, native_compaction_used=False, evaluator_result=QualityStatus.PASS))
    if overrides:
        result = TelemetryRecord.from_dict(result.to_dict() | overrides, labels=labels())
    return result


def test_record_round_trip_and_fixed_schema():
    r = record()
    assert set(r.to_dict()) == PUBLIC_FIELDS
    assert TelemetryRecord.from_json(r.to_json(), labels=labels()) == r
    assert r.estimated_cost_before == Decimal("0.1100")
    assert r.estimated_cost_after == Decimal("0.0500")
    assert r.estimated_net_saving == Decimal("0.0600")
    assert r.timestamp_bucket == "2026-09-26T03:00:00Z"
    assert r.observed_latency_bucket is LatencyBucket.MEDIUM
    with pytest.raises(FrozenInstanceError):
        r.model = "CHANGED"
    assert all(type(value) not in (list, dict, tuple) for value in r.to_dict().values())


@pytest.mark.parametrize("count,bucket", [(0, TokenBucket.ZERO), (1, TokenBucket.TINY), (1023, TokenBucket.TINY),
    (1024, TokenBucket.SMALL), (8191, TokenBucket.SMALL), (8192, TokenBucket.MEDIUM),
    (32767, TokenBucket.MEDIUM), (32768, TokenBucket.LARGE), (131071, TokenBucket.LARGE), (131072, TokenBucket.HUGE)])
def test_token_bucket_boundaries(count, bucket):
    assert token_bucket(count) is bucket


@pytest.mark.parametrize("count,bucket", [(0, DocumentCountBucket.ZERO), (1, DocumentCountBucket.FEW),
    (4, DocumentCountBucket.FEW), (5, DocumentCountBucket.SOME), (15, DocumentCountBucket.SOME),
    (16, DocumentCountBucket.MANY), (63, DocumentCountBucket.MANY), (64, DocumentCountBucket.LARGE)])
def test_document_bucket_boundaries(count, bucket):
    assert document_bucket(count) is bucket


@pytest.mark.parametrize("stable,total,bucket", [(0, 0, RatioBucket.ZERO), (0, 10, RatioBucket.ZERO),
    (1, 100, RatioBucket.LOW), (24, 100, RatioBucket.LOW), (25, 100, RatioBucket.MEDIUM),
    (50, 100, RatioBucket.HIGH), (75, 100, RatioBucket.VERY_HIGH), (100, 100, RatioBucket.ALL)])
def test_ratio_bucket_boundaries(stable, total, bucket):
    assert ratio_bucket(stable, total) is bucket


@pytest.mark.parametrize("value,bucket", [(None, LatencyBucket.UNKNOWN), (0, LatencyBucket.ZERO),
    (0.1, LatencyBucket.FAST), (49.9, LatencyBucket.FAST), (50, LatencyBucket.SHORT),
    (200, LatencyBucket.MEDIUM), (1000, LatencyBucket.LONG), (5000, LatencyBucket.VERY_LONG)])
def test_latency_bucket_boundaries(value, bucket):
    assert latency_bucket(value) is bucket


@pytest.mark.parametrize("bad", [True, -1, "SECRET_BAD_MEASUREMENT", float("nan"), float("inf")])
def test_invalid_measurements_rejected_without_echo(bad):
    for function in (latency_bucket, token_bucket, document_bucket):
        with pytest.raises(TelemetryRejected) as caught:
            function(bad)
        assert "SECRET" not in str(caught.value)


def test_timestamp_is_hourly_utc_and_aware_only():
    local = datetime(2026, 9, 26, 9, 16, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert timestamp_bucket(local) == "2026-09-26T03:00:00Z"
    with pytest.raises(TelemetryRejected):
        timestamp_bucket(datetime(2026, 9, 26))


def test_money_rounding_is_coarse_and_unknown_stays_unknown():
    assert coarse_cost(0.00014) == Decimal("0.0001")
    assert coarse_cost(0.00015) == Decimal("0.0002")
    assert coarse_cost(-0.00015) == Decimal("-0.0002")
    assert coarse_cost(None) is None
    f, p = features(privacy_status=PrivacyStatus.BLOCKED), policy()
    stopped = plan_request(f, prices(), caps(), p)
    r = build_telemetry_record(f, stopped, labels=labels(), timestamp=TIMESTAMP)
    assert r.estimated_cost_before is None and r.estimated_cost_after is None and r.estimated_net_saving is None


def test_planning_does_not_claim_observed_cache_or_compaction_use():
    f, p = features(), policy()
    decision = plan_request(f, prices(), caps(), p, (candidate(f, p, strategy=Strategy.NATIVE_COMPACTION),))
    r = build_telemetry_record(f, decision, labels=labels(), timestamp=TIMESTAMP)
    assert r.cache_used is None and r.native_compaction_used is None
    assert r.optimized_input_token_bucket is None and r.observed_latency_bucket is LatencyBucket.UNKNOWN
    assert r.added_latency_bucket is LatencyBucket.UNKNOWN
    assert r.evaluator_result is QualityStatus.UNKNOWN
    observed = build_telemetry_record(f, decision, labels=labels(), timestamp=TIMESTAMP,
        observation=TelemetryObservation(native_compaction_used=True))
    assert observed.native_compaction_used is True


def test_sink_protocols_and_null_sink_store_nothing():
    r = record()
    for sink in (NullTelemetrySink(labels=labels()), InMemoryTelemetrySink(labels=labels())):
        assert isinstance(sink, TelemetrySink)
        sink.write(r)
    assert NullTelemetrySink.__slots__ == ("_labels",)


def test_memory_sink_copies_validated_data_and_bounds_capacity():
    sink = InMemoryTelemetrySink(labels=labels(), max_records=1)
    r = record()
    payload = r.to_dict()
    sink.write(payload)
    payload["model"] = "SECRET_LATER_MUTATION"
    assert sink.records[0] == r and sink.records[0] is not r
    with pytest.raises(TelemetrySinkError):
        sink.write(r)
    assert len(sink.records) == 1
    sink.clear()
    assert sink.records == ()


def test_json_sink_appends_valid_metadata_and_can_reopen(tmp_path):
    path = tmp_path / "metadata.jsonl"
    sink = JSONLineMetadataSink(path, labels=labels())
    r = record()
    sink.write(r)
    sink.write(r.to_dict())
    JSONLineMetadataSink(path, labels=labels()).write(r)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert all(TelemetryRecord.from_json(line, labels=labels()) == r for line in lines)
    assert all(set(json.loads(line)) == PUBLIC_FIELDS for line in lines)


def test_thousands_of_writes_remain_schema_only(tmp_path):
    memory = InMemoryTelemetrySink(labels=labels())
    disk = JSONLineMetadataSink(tmp_path / "thousands.jsonl", labels=labels())
    r = record()
    for _ in range(3000):
        event = TelemetryRecord.from_dict(r.to_dict() | {"request_id": str(uuid4())}, labels=labels())
        memory.write(event)
        disk.write(event)
    assert len(memory.records) == 3000
    lines = (tmp_path / "thousands.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3000
    assert len({item.request_id for item in memory.records}) == 3000
    assert all(set(json.loads(line)) == PUBLIC_FIELDS for line in lines)
    assert not any("prompt" in line or "embedding" in line or "authorization" in line for line in lines)


def test_single_sink_threaded_writes_do_not_interleave(tmp_path):
    sink = JSONLineMetadataSink(tmp_path / "threaded.jsonl", labels=labels())
    memory = InMemoryTelemetrySink(labels=labels())
    r = record()
    def write(_):
        sink.write(r)
        memory.write(r)
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(write, range(100)))
    lines = (tmp_path / "threaded.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 100 and len(memory.records) == 100
    assert all(TelemetryRecord.from_json(line, labels=labels()) == r for line in lines)


def test_versions_require_approved_numeric_labels():
    with pytest.raises(TelemetryRejected):
        record(optimizer_version="9.9.9")
    with pytest.raises(TelemetryRejected):
        record(planner_policy_version="SECRET_POLICY_LABEL")
    with pytest.raises(TelemetryRejected):
        TelemetryLabels(allowed_routes={("TEST", "MODEL")})


def test_no_implicit_provider_allowlist():
    with pytest.raises(TelemetryRejected):
        TelemetryRecord.from_dict(record().to_dict(), labels=TelemetryLabels())
    with pytest.raises(TelemetryRejected):
        NullTelemetrySink().write(record())


def test_opaque_uuid4_and_timestamp_schema_validation():
    for changes in ({"request_id": "SECRET_NON_UUID"}, {"request_id": str(UUID(int=0))},
        {"timestamp_bucket": "2026-09-26T03:46:00Z"}, {"timestamp_bucket": "2026-02-30T03:00:00Z"}):
        with pytest.raises(TelemetryRejected):
            record(**changes)


def test_usage_flag_consistency_and_cost_precision_rejected():
    for changes in ({"cache_used": True}, {"native_compaction_used": True},
        {"estimated_cost_after": "0.00011"}, {"estimated_cost_before": "-0.1"},
        {"estimated_cost_before": "NaN"}, {"cache_used": 1}):
        with pytest.raises(TelemetryRejected):
            record(**changes)
