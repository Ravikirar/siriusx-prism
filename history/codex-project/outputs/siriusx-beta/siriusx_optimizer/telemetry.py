"""Explicit metadata-only telemetry; never automatically wired into analysis/planning."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Protocol, runtime_checkable, cast

from .contracts import Contract, PlannerDecision, RequestFeatures
from .version import __version__
from .enums import QualityStatus
from .telemetry_schema import (TelemetryLabels, TelemetryRecord, TelemetryRejected, coarse_cost,
    document_bucket, latency_bucket, ratio_bucket, reject_sensitive_fields, timestamp_bucket, token_bucket)


class TelemetrySinkError(RuntimeError):
    """A safe storage failure with no paths, record text, or exception details."""


@dataclass(frozen=True, slots=True, kw_only=True)
class TelemetryObservation(Contract):
    optimized_input_tokens: int | None = None
    observed_latency_ms: float | None = None
    added_latency_ms: float | None = None
    cache_used: bool | None = None
    native_compaction_used: bool | None = None
    evaluator_result: QualityStatus = QualityStatus.UNKNOWN


def build_telemetry_record(features: RequestFeatures, decision: PlannerDecision, *,
        labels: TelemetryLabels, timestamp: datetime, observation: TelemetryObservation = TelemetryObservation(),
        optimizer_version: str = __version__, planner_policy_version: str = "1.0") -> TelemetryRecord:
    """Only typed derived metadata accepted; no raw request or exception parameter.

    Usage flags and observed counts are unknown until explicitly measured. Planning
    a cache/compaction strategy does not establish that it was executed or used.
    """
    failed = False
    result = None
    try:
        if type(features) is not RequestFeatures or type(decision) is not PlannerDecision or type(observation) is not TelemetryObservation:
            raise ValueError("Rejected")
        known = decision.cost_estimates_available
        result = TelemetryRecord(labels=labels, request_id=features.request_id,
            timestamp_bucket=timestamp_bucket(timestamp), provider=decision.target_provider or features.provider,
            model=decision.target_model, original_input_token_bucket=token_bucket(features.original_input_tokens),
            optimized_input_token_bucket=None if observation.optimized_input_tokens is None else token_bucket(observation.optimized_input_tokens),
            stable_prefix_ratio_bucket=ratio_bucket(features.stable_prefix_tokens, features.original_input_tokens),
            cache_eligible=features.cache_eligible, cache_used=observation.cache_used,
            native_compaction_used=observation.native_compaction_used,
            retrieved_document_count_bucket=document_bucket(features.retrieved_document_count),
            chosen_strategy=decision.selected_strategy, reason_code=decision.reason_code,
            estimated_cost_before=coarse_cost(decision.expected_cost_before_usd if known else None),
            estimated_cost_after=coarse_cost(decision.expected_cost_after_usd if known else None),
            estimated_net_saving=coarse_cost(decision.expected_net_value_usd if known else None),
            observed_latency_bucket=latency_bucket(observation.observed_latency_ms),
            added_latency_bucket=latency_bucket(observation.added_latency_ms), evaluator_result=observation.evaluator_result,
            fallback_action=decision.fallback_action, cache_impact=decision.cache_impact,
            optimizer_version=optimizer_version, planner_policy_version=planner_policy_version)
    except Exception:
        failed = True
    if failed:
        del features, decision, observation, optimizer_version, planner_policy_version
        raise TelemetryRejected("Telemetry record rejected")
    return cast(TelemetryRecord, result)


@runtime_checkable
class TelemetrySink(Protocol):
    def write(self, record: TelemetryRecord | dict[str, object]) -> None:
        """Reject any non-schema/sensitive fields before any retention or I/O."""
        ...


def _validated_copy(record: TelemetryRecord | dict[str, object], labels: TelemetryLabels) -> TelemetryRecord:
    failed = False
    result = None
    try:
        if type(record) is TelemetryRecord:
            result = TelemetryRecord.from_dict(record.to_dict(), labels=labels)
        elif type(record) is dict:
            reject_sensitive_fields(record)
            result = TelemetryRecord.from_dict(record, labels=labels)
        else:
            raise ValueError("Rejected")
    except Exception:
        failed = True
    if failed:
        del record
        raise TelemetryRejected("Telemetry record rejected")
    return cast(TelemetryRecord, result)


class NullTelemetrySink:
    __slots__ = ("_labels",)

    def __init__(self, *, labels: TelemetryLabels = TelemetryLabels()) -> None:
        if type(labels) is not TelemetryLabels:
            raise TelemetryRejected("Telemetry configuration rejected")
        self._labels = labels

    def write(self, record: TelemetryRecord | dict[str, object]) -> None:
        failed = False
        try:
            _validated_copy(record, self._labels)
        except Exception:
            failed = True
        if failed:
            del record
            raise TelemetryRejected("Telemetry record rejected")


class InMemoryTelemetrySink:
    """Test sink: stores validated copies, never caller-owned dictionaries."""
    __slots__ = ("_labels", "_records", "_max_records", "_lock")

    def __init__(self, *, labels: TelemetryLabels = TelemetryLabels(), max_records: int = 10000) -> None:
        if type(labels) is not TelemetryLabels or type(max_records) is not int or max_records < 1:
            raise TelemetryRejected("Telemetry configuration rejected")
        self._labels, self._max_records = labels, max_records
        self._records: list[TelemetryRecord] = []
        self._lock = Lock()

    @property
    def records(self) -> tuple[TelemetryRecord, ...]:
        with self._lock:
            return tuple(self._records)

    def write(self, record: TelemetryRecord | dict[str, object]) -> None:
        failed = False
        validated = None
        try:
            validated = _validated_copy(record, self._labels)
        except Exception:
            failed = True
        if failed:
            del record
            raise TelemetryRejected("Telemetry record rejected")
        with self._lock:
            if len(self._records) >= self._max_records:
                raise TelemetrySinkError("Metadata sink capacity exceeded")
            self._records.append(cast(TelemetryRecord, validated))

    def clear(self) -> None:
        with self._lock:
            self._records.clear()


class JSONLineMetadataSink:
    """Local development only. Validate whole records before opening an output file.

    Use a dedicated metadata file. On first write, preexisting lines are checked;
    malformed or non-schema contents are refused, never scrubbed or overwritten.
    The lock serializes writes within this sink; multi-process use is unsupported.
    """
    __slots__ = ("_labels", "_path", "_lock", "_checked")

    def __init__(self, path: str | Path, *, labels: TelemetryLabels = TelemetryLabels()) -> None:
        if type(labels) is not TelemetryLabels or not isinstance(path, (str, Path)):
            raise TelemetryRejected("Telemetry configuration rejected")
        self._path = Path(path)
        self._labels = labels
        self._lock = Lock()
        self._checked = False

    def _write_metadata(self, validated: TelemetryRecord) -> None:
        line = validated.to_json() + "\n"
        with self._lock:
            if not self._checked and self._path.exists():
                with self._path.open("r", encoding="utf-8") as existing:
                    for entry in existing:
                        TelemetryRecord.from_json(entry.rstrip("\n"), labels=self._labels)
            with self._path.open("a", encoding="utf-8", newline="\n") as output_file:
                output_file.write(line)
            self._checked = True

    def write(self, record: TelemetryRecord | dict[str, object]) -> None:
        rejected = failed = False
        try:
            validated = _validated_copy(record, self._labels)
            self._write_metadata(validated)
        except TelemetryRejected:
            rejected = True
        except Exception:
            failed = True
        if rejected or failed:
            del record
            if rejected:
                raise TelemetryRejected("Telemetry record rejected")
            raise TelemetrySinkError("Metadata sink write failed")
