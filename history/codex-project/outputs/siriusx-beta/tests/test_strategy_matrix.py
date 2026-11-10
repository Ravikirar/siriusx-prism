"""Deterministic decision matrix. Prices are synthetic TEST DATA only."""
from dataclasses import replace
from uuid import UUID

import pytest

from siriusx_optimizer import (CacheImpact, FallbackAction, PlannerPolicy, PrivacyStatus,
    ProviderCapabilities, ProviderPricing, ReasonCode, RequestFeatures, Strategy, default_policy)
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy


def features(**changes):
    values = dict(request_id=UUID("00000000-0000-4000-8000-000000000001"), provider="TEST", target_model="MODEL",
        original_input_tokens=50000, estimated_output_tokens=1000, stable_prefix_tokens=0, dynamic_tokens=50000,
        retrieved_document_count=40, duplicate_token_estimate=30000, low_relevance_token_estimate=30000,
        tool_schema_tokens=0, image_count=0, cache_eligible=False, estimated_cache_hit_probability=0.0,
        native_compaction_available=True, target_latency_ms=1000.0, semantic_compression_allowed=True,
        model_routing_allowed=True, privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True,
        high_stakes=False, user_bypass=False, tokenizer_confidence=0.95)
    values.update(changes)
    return RequestFeatures(**values)


def prices(**changes):
    values = dict(provider="TEST", model="MODEL", input_cost_per_million=2.0,
        cached_input_cost_per_million=0.2, output_cost_per_million=10.0)
    values.update(changes)
    return ProviderPricing(**values)


def caps(**changes):
    values = dict(provider="TEST", model="MODEL", supports_prompt_cache=True, supports_native_compaction=True,
        supports_streaming=True, supports_tools=True, supports_vision=True, context_window=200000,
        cache_minimum_tokens=1024, cache_requires_exact_prefix=True)
    values.update(changes)
    return ProviderCapabilities(**values)


def policy(**changes):
    return replace(default_policy(), **({"allow_semantic_compression": True, "allow_model_routing": True,
        "allow_native_compaction": True} | changes))


def candidate(f, p, *, strategy=Strategy.PRUNE_CONTEXT, target_pricing=None, target_capabilities=None, **changes):
    values = dict(strategy=strategy, input_tokens=20000, output_tokens=f.estimated_output_tokens,
        quality_failure_probability=0.0, quality_confidence=1.0)
    values.update(changes)
    return estimate_strategy(f, prices(), caps(), p, StrategyProjection(**values),
        target_pricing=target_pricing, target_capabilities=target_capabilities)


CASES = [
    "tiny_600", "cache_preserving", "redundant_rag", "native_compaction", "expensive_compressor",
    "low_quality_raw_allowed", "low_quality_raw_forbidden", "privacy_blocked", "optimizer_error_allowed",
    "optimizer_error_forbidden", "below_margin", "latency_exceeded", "routing_forbidden", "user_bypass",
    "destroyed_cache_discount", "unknown_quality", "best_positive_strategy",
]


@pytest.mark.parametrize("case", CASES)
def test_required_strategy_matrix(case, monkeypatch):
    f, p, candidates = features(), policy(), ()
    expected = Strategy.NO_OP
    if case == "tiny_600":
        f = features(original_input_tokens=600, dynamic_tokens=600, duplicate_token_estimate=0, low_relevance_token_estimate=0)
        candidates = (candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, input_tokens=300, compressor_cost_usd=0.001),)
    elif case in {"cache_preserving", "destroyed_cache_discount"}:
        f = features(stable_prefix_tokens=40000, dynamic_tokens=10000, cache_eligible=True,
            estimated_cache_hit_probability=1.0 if case == "cache_preserving" else 0.9, stable_prefix_reusable=True)
        candidates = (candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, compressor_cost_usd=0.005),
            candidate(f, p, strategy=Strategy.CACHE_ALIGN, input_tokens=50000,
                cacheable_input_tokens=40000, cache_hit_probability=1.0))
        expected = Strategy.NO_OP if case == "cache_preserving" else Strategy.CACHE_ALIGN
    elif case == "redundant_rag":
        candidates = (candidate(f, p, strategy=Strategy.DEDUPLICATE),)
        expected = Strategy.DEDUPLICATE
    elif case == "native_compaction":
        candidates = (candidate(f, p, strategy=Strategy.NATIVE_COMPACTION, input_tokens=10000),
            candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, compressor_cost_usd=0.01))
        expected = Strategy.NATIVE_COMPACTION
    elif case == "expensive_compressor":
        candidates = (candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, compressor_cost_usd=0.2),)
    elif case in {"low_quality_raw_allowed", "low_quality_raw_forbidden"}:
        f = replace(f, original_route_allowed=case == "low_quality_raw_allowed")
        candidates = (candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, quality_confidence=0.9),)
        expected = Strategy.RAW_FORWARD if f.original_route_allowed else Strategy.STOP
    elif case == "privacy_blocked":
        f = replace(f, privacy_status=PrivacyStatus.BLOCKED)
        candidates = (candidate(f, p),)
        expected = Strategy.STOP
    elif case in {"optimizer_error_allowed", "optimizer_error_forbidden"}:
        import siriusx_optimizer.planner as module
        def failure(*args):
            raise RuntimeError("SECRET_EXCEPTION_SHOULD_NOT_LEAK")
        monkeypatch.setattr(module, "original_cost", failure)
        f = replace(f, original_route_allowed=case == "optimizer_error_allowed")
        expected = Strategy.RAW_FORWARD if f.original_route_allowed else Strategy.STOP
    elif case == "below_margin":
        candidates = (candidate(f, p, input_tokens=49999),)
    elif case == "latency_exceeded":
        candidates = (candidate(f, p, added_latency_ms=101),)
    elif case == "routing_forbidden":
        p = replace(p, allow_model_routing=False)
        candidates = (candidate(f, p, strategy=Strategy.MODEL_ROUTE, input_tokens=50000,
            destination_route_allowed=True, target_pricing=prices(provider="OTHER", model="CHEAPER", input_cost_per_million=1.0),
            target_capabilities=caps(provider="OTHER", model="CHEAPER")),)
    elif case == "user_bypass":
        f = replace(f, user_bypass=True)
        candidates = (candidate(f, p),)
        expected = Strategy.RAW_FORWARD
    elif case == "unknown_quality":
        candidates = (candidate(f, p, strategy=Strategy.SEMANTIC_COMPRESSION, quality_failure_probability=None),)
    elif case == "best_positive_strategy":
        candidates = (candidate(f, p, input_tokens=30000), candidate(f, p, strategy=Strategy.DEDUPLICATE))
        expected = Strategy.DEDUPLICATE
    result = plan_request(f, prices(), caps(), p, candidates)
    assert result.selected_strategy is expected
    assert len(result.considered_strategies) == len(candidates)
    assert result.explanation_text and "SECRET" not in result.explanation_text
    if expected is Strategy.STOP:
        assert result.fallback_action is FallbackAction.STOP and not result.raw_forward_permitted
    if expected is Strategy.RAW_FORWARD:
        assert result.fallback_action is FallbackAction.RAW_FORWARD and result.raw_forward_permitted
    if expected not in {Strategy.STOP, Strategy.NO_OP, Strategy.RAW_FORWARD}:
        assert result.expected_net_value_usd > 0
        assert result.expected_cost_after_usd < result.expected_cost_before_usd
    if case == "destroyed_cache_discount":
        destroyed = next(c for c in result.considered_strategies if c.strategy is Strategy.SEMANTIC_COMPRESSION)
        assert destroyed.cache_discount_destroyed_usd == pytest.approx(0.0648)
        assert destroyed.expected_net_value_usd == pytest.approx(-0.0098)
        assert result.cache_impact is CacheImpact.IMPROVED
    if case == "unknown_quality":
        assert ReasonCode.QUALITY_UNKNOWN in result.explanation
        assert result.considered_strategies[0].expected_net_value_usd is None
