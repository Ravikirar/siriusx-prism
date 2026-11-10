"""Strict content-blind telemetry schema, with explicit trusted label catalogs."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from enum import StrEnum
import json
import math
import re
import unicodedata
from uuid import UUID
from typing import Any, cast

from .enums import CacheImpact, FallbackAction, QualityStatus, ReasonCode, Strategy


class TelemetryRejected(ValueError):
    """Rejection never contains a field name, input value, or nested exception."""


class TokenBucket(StrEnum):
    ZERO = "0"
    TINY = "1-1023"
    SMALL = "1024-8191"
    MEDIUM = "8192-32767"
    LARGE = "32768-131071"
    HUGE = "131072+"


class DocumentCountBucket(StrEnum):
    ZERO = "0"
    FEW = "1-4"
    SOME = "5-15"
    MANY = "16-63"
    LARGE = "64+"


class RatioBucket(StrEnum):
    ZERO = "0%"
    LOW = "(0,25)%"
    MEDIUM = "[25,50)%"
    HIGH = "[50,75)%"
    VERY_HIGH = "[75,100)%"
    ALL = "100%"


class LatencyBucket(StrEnum):
    UNKNOWN = "unknown"
    ZERO = "0ms"
    FAST = "(0,50)ms"
    SHORT = "[50,200)ms"
    MEDIUM = "[200,1000)ms"
    LONG = "[1000,5000)ms"
    VERY_LONG = "[5000,+)ms"


COST_QUANTUM = Decimal("0.0001")
FORBIDDEN_KEYS = frozenset({"prompt", "messages", "message", "content", "authorization",
    "apikey", "secret", "embedding", "output", "responsebody", "cookie", "cookies",
    "headers", "document", "documents", "url", "urls", "fingerprint", "hash", "stacktrace",
    "traceback", "password", "credential", "credentials", "tokenvector"})


def _scan(value: object, depth: int, active: set[int], budget: list[int]) -> None:
    budget[0] += 1
    if depth > 64 or budget[0] > 10000:
        raise ValueError("Rejected")
    if type(value) is dict:
        if id(value) in active:
            raise ValueError("Rejected")
        active.add(id(value))
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("Rejected")
            normalized = unicodedata.normalize("NFKC", key).casefold()
            compact = "".join(char for char in normalized if char.isalnum())
            # Exact known-schema names are permitted (e.g. document count bucket).
            if key not in PUBLIC_FIELDS and any(word in compact for word in FORBIDDEN_KEYS):
                raise ValueError("Rejected")
            _scan(item, depth + 1, active, budget)
        active.remove(id(value))
    elif type(value) in (list, tuple):
        if id(value) in active:
            raise ValueError("Rejected")
        active.add(id(value))
        for item in cast(list[object] | tuple[object, ...], value):
            _scan(item, depth + 1, active, budget)
        active.remove(id(value))
    elif value is not None and type(value) not in (str, int, float, bool, Decimal, UUID) and not isinstance(value, StrEnum):
        raise ValueError("Rejected")


def reject_sensitive_fields(value: object) -> None:
    """Check all dictionary/list nesting; never redact or print rejected input."""
    failed = False
    try:
        _scan(value, 0, set(), [0])
    except Exception:
        failed = True
    if failed:
        del value
        raise TelemetryRejected("Telemetry record rejected")


def _label(value: str, *, model: bool = False) -> None:
    pattern = r"[A-Za-z0-9][A-Za-z0-9_.\-/]{0,95}" if model else r"[A-Za-z][A-Za-z0-9_.-]{0,63}"
    if type(value) is not str or not re.fullmatch(pattern, value):
        raise ValueError("Rejected")


def _version(value: str) -> None:
    from .version import __version__
    if type(value) is str and value == __version__:
        return
    if type(value) is not str or not re.fullmatch(r"\d{1,3}\.\d{1,3}(?:\.\d{1,3})?", value, flags=re.ASCII):
        raise ValueError("Rejected")


@dataclass(frozen=True, slots=True, kw_only=True)
class TelemetryLabels:
    """Trusted deployment configuration only; never derive these from payloads."""
    allowed_routes: frozenset[tuple[str, str]] = frozenset()
    from .version import __version__
    optimizer_versions: frozenset[str] = frozenset({__version__})
    planner_policy_versions: frozenset[str] = frozenset({"1.0"})

    def __post_init__(self) -> None:
        failed = False
        try:
            if type(self.allowed_routes) is not frozenset or type(self.optimizer_versions) is not frozenset or type(self.planner_policy_versions) is not frozenset:
                raise ValueError("Rejected")
            for route in self.allowed_routes:
                if type(route) is not tuple or len(route) != 2:
                    raise ValueError("Rejected")
                _label(route[0])
                _label(route[1], model=True)
            for version in self.optimizer_versions | self.planner_policy_versions:
                _version(version)
        except Exception:
            failed = True
        if failed:
            raise TelemetryRejected("Telemetry configuration rejected")


PUBLIC_FIELDS = frozenset({"request_id", "timestamp_bucket", "provider", "model",
    "original_input_token_bucket", "optimized_input_token_bucket", "stable_prefix_ratio_bucket",
    "cache_eligible", "cache_used", "native_compaction_used", "retrieved_document_count_bucket",
    "chosen_strategy", "reason_code", "estimated_cost_before", "estimated_cost_after",
    "estimated_net_saving", "observed_latency_bucket", "added_latency_bucket", "evaluator_result",
    "fallback_action", "cache_impact", "optimizer_version", "planner_policy_version"})
ENUM_FIELDS = {
    "original_input_token_bucket": TokenBucket, "optimized_input_token_bucket": TokenBucket,
    "stable_prefix_ratio_bucket": RatioBucket, "retrieved_document_count_bucket": DocumentCountBucket,
    "chosen_strategy": Strategy, "reason_code": ReasonCode, "observed_latency_bucket": LatencyBucket,
    "added_latency_bucket": LatencyBucket, "evaluator_result": QualityStatus,
    "fallback_action": FallbackAction, "cache_impact": CacheImpact,
}


def _validate_metadata(metadata: dict[str, object], labels: TelemetryLabels) -> dict[str, object]:
    reject_sensitive_fields(metadata)
    if type(metadata) is not dict or set(metadata) != PUBLIC_FIELDS or type(labels) is not TelemetryLabels:
        raise ValueError("Rejected")
    data: dict[str, Any] = metadata.copy()
    for key, enum in ENUM_FIELDS.items():
        value = data[key]
        if key == "optimized_input_token_bucket" and value is None:
            continue
        if type(value) not in (str, enum):
            raise ValueError("Rejected")
        data[key] = enum(value)
    request_id = data["request_id"]
    if type(request_id) is str:
        request_id = UUID(request_id)
    if type(request_id) is not UUID or request_id.version != 4:
        raise ValueError("Rejected")
    data["request_id"] = request_id
    timestamp = data["timestamp_bucket"]
    if type(timestamp) is not str:
        raise ValueError("Rejected")
    parsed = datetime.strptime(timestamp, "%Y-%m-%dT%H:00:00Z")
    if parsed.strftime("%Y-%m-%dT%H:00:00Z") != timestamp:
        raise ValueError("Rejected")
    _label(data["provider"])
    _label(data["model"], model=True)
    if (data["provider"], data["model"]) not in labels.allowed_routes:
        raise ValueError("Rejected")
    for key in ("optimizer_version", "planner_policy_version"):
        _version(data[key])
    if data["optimizer_version"] not in labels.optimizer_versions or data["planner_policy_version"] not in labels.planner_policy_versions:
        raise ValueError("Rejected")
    if type(data["cache_eligible"]) is not bool:
        raise ValueError("Rejected")
    for key in ("cache_used", "native_compaction_used"):
        if data[key] is not None and type(data[key]) is not bool:
            raise ValueError("Rejected")
    if data["cache_used"] is True and data["cache_eligible"] is not True:
        raise ValueError("Rejected")
    if data["native_compaction_used"] is True and data["chosen_strategy"] is not Strategy.NATIVE_COMPACTION:
        raise ValueError("Rejected")
    if data["chosen_strategy"] is Strategy.STOP and (data["fallback_action"] is not FallbackAction.STOP or data["cache_used"] is True or data["native_compaction_used"] is True):
        raise ValueError("Rejected")
    for key in ("estimated_cost_before", "estimated_cost_after", "estimated_net_saving"):
        value = data[key]
        if value is None:
            continue
        if type(value) not in (str, Decimal):
            raise ValueError("Rejected")
        amount = Decimal(value)
        if not amount.is_finite() or abs(amount) > Decimal(1_000_000) or (key != "estimated_net_saving" and amount < 0):
            raise ValueError("Rejected")
        with localcontext() as context:
            context.prec = 50
            if amount != amount.quantize(COST_QUANTUM):
                raise ValueError("Rejected")
        data[key] = amount
    return cast(dict[str, object], data)


@dataclass(frozen=True, slots=True, kw_only=True, init=False)
class TelemetryRecord:
    """Only flat, allowlisted metadata. No free-form fields or content containers."""
    request_id: UUID
    timestamp_bucket: str
    provider: str
    model: str
    original_input_token_bucket: TokenBucket
    optimized_input_token_bucket: TokenBucket | None
    stable_prefix_ratio_bucket: RatioBucket
    cache_eligible: bool
    cache_used: bool | None
    native_compaction_used: bool | None
    retrieved_document_count_bucket: DocumentCountBucket
    chosen_strategy: Strategy
    reason_code: ReasonCode
    estimated_cost_before: Decimal | None
    estimated_cost_after: Decimal | None
    estimated_net_saving: Decimal | None
    observed_latency_bucket: LatencyBucket
    added_latency_bucket: LatencyBucket
    evaluator_result: QualityStatus
    fallback_action: FallbackAction
    cache_impact: CacheImpact
    optimizer_version: str
    planner_policy_version: str
    _labels: TelemetryLabels = field(repr=False, compare=False)

    def __init__(self, *, labels: TelemetryLabels, **metadata: object) -> None:
        failed = False
        data = None
        try:
            data = _validate_metadata(metadata, labels)
        except Exception:
            failed = True
        if failed:
            del metadata, data
            raise TelemetryRejected("Telemetry record rejected")
        for key, value in cast(dict[str, object], data).items():
            object.__setattr__(self, key, value)
        object.__setattr__(self, "_labels", labels)

    def to_dict(self) -> dict[str, object]:
        failed = False
        data = None
        try:
            if type(self) is not TelemetryRecord:
                raise ValueError("Rejected")
            data = _validate_metadata({key: getattr(self, key) for key in PUBLIC_FIELDS}, self._labels)
            for key, value in cast(dict[str, object], data).items():
                if isinstance(value, (StrEnum, UUID)):
                    data[key] = str(value)
                elif type(value) is Decimal:
                    data[key] = format(value, ".4f")
        except Exception:
            failed = True
        if failed:
            del data
            raise TelemetryRejected("Telemetry record rejected")
        return cast(dict[str, object], data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, metadata: dict[str, object], *, labels: TelemetryLabels) -> TelemetryRecord:
        failed = False
        result = None
        try:
            if cls is not TelemetryRecord or type(metadata) is not dict:
                raise ValueError("Rejected")
            result = cls(labels=labels, **metadata)
        except Exception:
            failed = True
        if failed:
            del metadata
            raise TelemetryRejected("Telemetry record rejected")
        return cast(TelemetryRecord, result)

    @classmethod
    def from_json(cls, serialized: str, *, labels: TelemetryLabels) -> TelemetryRecord:
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Rejected")
                result[key] = value
            return result
        failed = False
        result = None
        try:
            if type(serialized) is not str or len(serialized) > 16384:
                raise ValueError("Rejected")
            result = cls.from_dict(json.loads(serialized, object_pairs_hook=unique), labels=labels)
        except Exception:
            failed = True
        if failed:
            del serialized
            raise TelemetryRejected("Telemetry record rejected")
        return cast(TelemetryRecord, result)


def token_bucket(count: int) -> TokenBucket:
    if type(count) is not int or count < 0:
        raise TelemetryRejected("Telemetry measurement rejected")
    if count == 0:
        return TokenBucket.ZERO
    for upper, bucket in ((1024, TokenBucket.TINY), (8192, TokenBucket.SMALL),
        (32768, TokenBucket.MEDIUM), (131072, TokenBucket.LARGE)):
        if count < upper:
            return bucket
    return TokenBucket.HUGE


def document_bucket(count: int) -> DocumentCountBucket:
    if type(count) is not int or count < 0:
        raise TelemetryRejected("Telemetry measurement rejected")
    if count == 0:
        return DocumentCountBucket.ZERO
    return DocumentCountBucket.FEW if count < 5 else DocumentCountBucket.SOME if count < 16 else DocumentCountBucket.MANY if count < 64 else DocumentCountBucket.LARGE


def ratio_bucket(stable: int, total: int) -> RatioBucket:
    if type(stable) is not int or type(total) is not int or not 0 <= stable <= total:
        raise TelemetryRejected("Telemetry measurement rejected")
    if stable == 0:
        return RatioBucket.ZERO
    if stable == total:
        return RatioBucket.ALL
    for percent, bucket in ((25, RatioBucket.LOW), (50, RatioBucket.MEDIUM), (75, RatioBucket.HIGH)):
        if stable * 100 < total * percent:
            return bucket
    return RatioBucket.VERY_HIGH


def latency_bucket(milliseconds: float | None) -> LatencyBucket:
    if milliseconds is None:
        return LatencyBucket.UNKNOWN
    if type(milliseconds) not in (int, float) or not math.isfinite(milliseconds) or milliseconds < 0:
        raise TelemetryRejected("Telemetry measurement rejected")
    if milliseconds == 0:
        return LatencyBucket.ZERO
    for upper, bucket in ((50, LatencyBucket.FAST), (200, LatencyBucket.SHORT),
        (1000, LatencyBucket.MEDIUM), (5000, LatencyBucket.LONG)):
        if milliseconds < upper:
            return bucket
    return LatencyBucket.VERY_LONG


def timestamp_bucket(timestamp: datetime) -> str:
    if type(timestamp) is not datetime or timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise TelemetryRejected("Telemetry measurement rejected")
    return timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00:00Z")


def coarse_cost(value: float | None) -> Decimal | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1_000_000:
        raise TelemetryRejected("Telemetry measurement rejected")
    with localcontext() as context:
        context.prec = 50
        return Decimal(str(value)).quantize(COST_QUANTUM, rounding=ROUND_HALF_EVEN)
