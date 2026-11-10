"""Immutable contracts only. No planning, persistence, or provider execution."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from enum import Enum
from types import UnionType
from typing import Any, Self, ClassVar, get_args, get_origin, get_type_hints
from uuid import UUID

from .enums import CacheImpact, FallbackAction, PrivacyStatus, QualityStatus, ReasonCode, Strategy
from .numeric import sane_number, MAX_TOKENS, MAX_MONEY, MAX_LATENCY_MS, NumericBoundsError


def _check(value: Any, annotation: Any, name: str) -> None:
    origin = get_origin(annotation)
    if origin is UnionType:
        for option in get_args(annotation):
            try:
                _check(value, option, name)
                return
            except NumericBoundsError:
                raise
            except (TypeError, ValueError):
                pass
        raise TypeError(f"{name}: invalid optional value")
    if origin is tuple:
        if not isinstance(value, tuple):
            raise TypeError(f"{name}: immutable tuple required")
        for item in value:
            _check(item, get_args(annotation)[0], name)
        return
    if annotation is float:
        if type(value) not in (int, float):
            raise ValueError(f"{name}: finite number required")
        sane_number(value, maximum=MAX_MONEY, minimum=-MAX_MONEY)
    elif annotation is int:
        if type(value) is not int:
            raise TypeError(f"{name}: integer required")
    elif annotation is bool:
        if type(value) is not bool:
            raise TypeError(f"{name}: boolean required")
    elif not isinstance(value, annotation):
        raise TypeError(f"{name}: {annotation.__name__} required")


def _encode(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Contract):
        return value.to_dict()
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    return value


def _decode(value: Any, annotation: Any) -> Any:
    origin = get_origin(annotation)
    if origin is UnionType:
        if value is None and type(None) in get_args(annotation):
            return None
        return _decode(value, next(t for t in get_args(annotation) if t is not type(None)))
    if origin is tuple:
        if not isinstance(value, list):
            raise TypeError("Serialized tuple must be an array")
        return tuple(_decode(item, get_args(annotation)[0]) for item in value)
    if isinstance(annotation, type) and issubclass(annotation, Contract):
        return annotation.from_dict(value)
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation(value)
    if annotation is UUID:
        return UUID(value)
    return value


class Contract:
    __slots__ = ()
    __dataclass_fields__: ClassVar[dict[str, Any]]

    def __post_init__(self) -> None:
        hints = get_type_hints(type(self))
        for field in fields(self):
            value = getattr(self, field.name)
            _check(value, hints[field.name], field.name)
            if value is None:
                continue
            if type(value) in (int, float):
                ceiling = MAX_TOKENS if hints[field.name] is int or int in get_args(hints[field.name]) else MAX_MONEY
                if field.name.endswith("_ms"):
                    ceiling = MAX_LATENCY_MS
                sane_number(value, maximum=ceiling, minimum=-ceiling)
                signed = {"expected_net_value_usd"}
                if field.name not in signed and value < 0:
                    raise ValueError(f"{field.name}: must be nonnegative")
                if ("probability" in field.name or "confidence" in field.name or field.name == "quality_risk") and value > 1:
                    raise ValueError(f"{field.name}: must be in [0, 1]")
            if field.name in {"provider", "model", "target_model"} and not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", value):
                raise ValueError(f"{field.name}: identifier required")

    def to_dict(self) -> dict[str, Any]:
        return {field.name: _encode(getattr(self, field.name)) for field in fields(self)}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), allow_nan=False, sort_keys=True)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        if not isinstance(value, dict):
            raise TypeError("Contract must be an object")
        hints = get_type_hints(cls)
        allowed = {field.name for field in fields(cls)}
        if value.keys() - allowed:
            raise ValueError("Unknown contract fields")
        return cls(**{key: _decode(item, hints[key]) for key, item in value.items()})

    @classmethod
    def from_json(cls, value: str) -> Self:
        def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result = {}
            for key, item in pairs:
                if key in result:
                    raise ValueError("Duplicate JSON field")
                result[key] = item
            return result
        return cls.from_dict(json.loads(value, object_pairs_hook=unique))


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderPricing(Contract):
    provider: str
    model: str
    input_cost_per_million: float
    cached_input_cost_per_million: float | None
    output_cost_per_million: float
    currency: str = "USD"
    long_context_threshold_tokens: int | None = None
    long_context_input_cost_per_million: float | None = None
    long_context_cached_input_cost_per_million: float | None = None
    long_context_output_cost_per_million: float | None = None

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency: three uppercase letters required")
        rates = (self.long_context_input_cost_per_million, self.long_context_cached_input_cost_per_million, self.long_context_output_cost_per_million)
        if any(rate is not None for rate in rates) and self.long_context_threshold_tokens is None:
            raise ValueError("Long context pricing requires a threshold")
        if self.long_context_threshold_tokens is not None and (self.long_context_threshold_tokens == 0 or self.long_context_input_cost_per_million is None):
            raise ValueError("Long context pricing requires a positive threshold and input rate")


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderCapabilities(Contract):
    provider: str
    model: str
    supports_prompt_cache: bool
    supports_native_compaction: bool
    supports_streaming: bool
    supports_tools: bool
    supports_vision: bool
    context_window: int
    cache_minimum_tokens: int
    cache_requires_exact_prefix: bool

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if self.context_window == 0:
            raise ValueError("Context window must be positive")
        if not self.supports_prompt_cache and (self.cache_minimum_tokens or self.cache_requires_exact_prefix):
            raise ValueError("Cache requirements require cache support")
        if self.cache_minimum_tokens > self.context_window:
            raise ValueError("Cache minimum exceeds context window")


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestFeatures(Contract):
    request_id: UUID
    provider: str
    target_model: str
    original_input_tokens: int
    estimated_output_tokens: int
    stable_prefix_tokens: int
    dynamic_tokens: int
    retrieved_document_count: int
    duplicate_token_estimate: int
    low_relevance_token_estimate: int
    tool_schema_tokens: int
    image_count: int
    cache_eligible: bool
    estimated_cache_hit_probability: float
    native_compaction_available: bool
    target_latency_ms: float
    semantic_compression_allowed: bool
    model_routing_allowed: bool
    privacy_status: PrivacyStatus
    original_route_allowed: bool
    high_stakes: bool
    user_bypass: bool
    chat_turn_count: int = 0
    tokenizer_confidence: float = 0.0
    tokenizer_exact: bool = False
    stable_prefix_reusable: bool = False

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if self.request_id.version != 4:
            raise ValueError("request_id must be an opaque UUID4")
        if self.stable_prefix_tokens + self.dynamic_tokens != self.original_input_tokens:
            raise ValueError("Stable and dynamic tokens must partition input")
        for key in ("duplicate_token_estimate", "low_relevance_token_estimate", "tool_schema_tokens"):
            if getattr(self, key) > self.original_input_tokens:
                raise ValueError(f"{key}: exceeds input")
        if not self.cache_eligible and self.estimated_cache_hit_probability != 0:
            raise ValueError("Ineligible cache cannot have hit probability")
        if self.tokenizer_exact and self.tokenizer_confidence != 1.0:
            raise ValueError("Exact tokenization requires confidence 1")


@dataclass(frozen=True, slots=True, kw_only=True)
class PlannerPolicy(Contract):
    minimum_quality_confidence: float
    minimum_net_saving_usd: float
    minimum_net_saving_percent: float
    max_added_latency_ms: float
    quality_failure_cost_usd: float
    allow_semantic_compression: bool
    allow_model_routing: bool
    allow_native_compaction: bool
    fail_open_on_optimizer_error: bool
    raw_fallback_allowed: bool
    allow_context_pruning: bool = True
    allow_high_stakes_lossy_optimization: bool = False

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if self.minimum_net_saving_percent > 100:
            raise ValueError("Saving percent must be in [0, 100]")

    def permits_raw_fallback(self, features: RequestFeatures) -> bool:
        return self.raw_fallback_allowed and features.privacy_status is PrivacyStatus.ALLOWED and features.original_route_allowed


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategyEstimate(Contract):
    strategy: Strategy
    estimated_target_cost: float
    estimated_compressor_cost: float
    estimated_added_latency_ms: float
    estimated_quality_failure_probability: float | None
    expected_quality_loss_usd: float | None
    cache_discount_destroyed_usd: float
    expected_net_value_usd: float | None
    expected_token_reduction: int
    cache_impact: CacheImpact
    confidence: float
    estimated_infrastructure_cost_usd: float = 0.0
    estimated_latency_penalty_usd: float = 0.0
    estimated_total_cost_usd: float | None = None
    target_provider: str | None = None
    target_model: str | None = None
    destination_route_allowed: bool | None = None
    destination_context_window: int | None = None
    estimated_input_tokens: int | None = None
    estimated_output_tokens: int | None = None
    native_compaction_lossless: bool = False
    estimated_cacheable_input_tokens: int | None = None
    estimated_cache_hit_probability: float | None = None
    latency_cost_per_ms_usd: float | None = None
    invalid_estimate: bool = False

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if (self.estimated_quality_failure_probability is None) != (self.expected_quality_loss_usd is None):
            raise ValueError("Unknown quality probability requires unknown expected loss")
        if self.target_provider is not None and not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", self.target_provider):
            raise ValueError("target_provider: identifier required")
        if self.destination_context_window == 0:
            raise ValueError("Destination context window must be positive")
        if self.native_compaction_lossless and self.strategy is not Strategy.NATIVE_COMPACTION:
            raise ValueError("Lossless compaction flag only applies to native compaction")
        if self.estimated_cacheable_input_tokens is not None and self.estimated_input_tokens is not None and self.estimated_cacheable_input_tokens > self.estimated_input_tokens:
            raise ValueError("Estimated cache pool exceeds input")


LOSSY_STRATEGIES = frozenset({Strategy.PRUNE_CONTEXT, Strategy.NATIVE_COMPACTION, Strategy.SEMANTIC_COMPRESSION, Strategy.MODEL_ROUTE})
PRIVACY_REASONS = frozenset({ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN, ReasonCode.RAW_ROUTE_FORBIDDEN})


@dataclass(frozen=True, slots=True, kw_only=True)
class PlannerDecision(Contract):
    selected_strategy: Strategy
    reason_code: ReasonCode
    target_model: str
    expected_net_value_usd: float
    expected_cost_before_usd: float
    expected_cost_after_usd: float
    expected_added_latency_ms: float
    quality_risk: float | None
    cache_impact: CacheImpact
    fallback_action: FallbackAction
    raw_forward_permitted: bool
    considered_strategies: tuple[StrategyEstimate, ...]
    # Structured reason codes only: unrestricted explanation text could leak content.
    explanation: tuple[ReasonCode, ...]
    privacy_status: PrivacyStatus
    original_route_allowed: bool
    destination_route_allowed: bool
    quality_status: QualityStatus
    quality_confidence: float | None
    minimum_quality_confidence: float
    decision_version: str = "1.0"
    target_provider: str | None = None
    cost_estimates_available: bool = True

    @property
    def explanation_text(self) -> str:
        """Readable fixed-format metadata; no caller-supplied narrative text."""
        reasons = "; ".join(reason.value.replace("_", " ").lower() for reason in self.explanation)
        cost_text = (f"Expected cost: ${self.expected_cost_before_usd:.8g} to ${self.expected_cost_after_usd:.8g}; "
            f"net value: ${self.expected_net_value_usd:.8g}" if self.cost_estimates_available else
            "Cost estimates are unavailable; no savings are assumed")
        return (f"Strategy: {self.selected_strategy.value}. Reasons: {reasons}. "
            f"{cost_text}; added latency: {self.expected_added_latency_ms:.8g} ms.")

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if self.target_provider is not None and not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", self.target_provider):
            raise ValueError("target_provider: identifier required")
        if self.decision_version != "1.0":
            raise ValueError("Unsupported decision version")
        denied = self.privacy_status is not PrivacyStatus.ALLOWED or not self.destination_route_allowed or self.reason_code in PRIVACY_REASONS
        if denied and (self.selected_strategy is not Strategy.STOP or self.fallback_action is not FallbackAction.STOP or self.raw_forward_permitted):
            raise ValueError("Privacy failure must STOP and must never raw-forward")
        if self.raw_forward_permitted and (not self.original_route_allowed or self.privacy_status is not PrivacyStatus.ALLOWED):
            raise ValueError("Raw forwarding requires an allowed original route and privacy")
        if self.selected_strategy is Strategy.STOP:
            if self.fallback_action is not FallbackAction.STOP or self.raw_forward_permitted:
                raise ValueError("STOP cannot authorize forwarding")
        elif self.fallback_action is FallbackAction.STOP:
            raise ValueError("STOP fallback requires STOP strategy")
        if self.fallback_action is FallbackAction.RAW_FORWARD and not self.raw_forward_permitted:
            raise ValueError("Raw fallback requires explicit permission")
        if self.selected_strategy is Strategy.RAW_FORWARD and (not self.raw_forward_permitted or self.fallback_action is not FallbackAction.RAW_FORWARD):
            raise ValueError("RAW_FORWARD requires permitted raw fallback")
        if self.selected_strategy is Strategy.NO_OP and not self.raw_forward_permitted:
            raise ValueError("NO_OP preserves the original route and requires permission")
        if self.selected_strategy in LOSSY_STRATEGIES:
            if self.quality_status is not QualityStatus.PASS or self.quality_confidence is None or self.quality_confidence < self.minimum_quality_confidence or self.quality_risk is None:
                raise ValueError("Lossy strategy fails the hard quality gate")
        if self.selected_strategy not in {Strategy.STOP, Strategy.NO_OP, Strategy.RAW_FORWARD}:
            if self.expected_net_value_usd <= 0:
                raise ValueError("Optimization requires positive net value")
            if not any(e.strategy is self.selected_strategy for e in self.considered_strategies):
                raise ValueError("Selected optimization requires a considered estimate")
