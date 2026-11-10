"""Local hooks and synthetic TEST DATA prices; no external services."""
from dataclasses import replace
import pytest
from siriusx_optimizer import AnalysisContext, PrivacyStatus, ProviderCapabilities, ProviderPricing, Strategy, analyze_request, default_policy, plan_request
from siriusx_optimizer.strategies import ChunkPermissions, ExecutionContext
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from legacy_fixtures import Fixture_conftest_MockNative_10 as MockNative
from legacy_fixtures import Fixture_conftest_MockCompressor_20 as MockCompressor

@pytest.fixture
def native_adapter():
    return MockNative()

@pytest.fixture
def compressor():
    return MockCompressor()

@pytest.fixture
def make_case():

    def build(strategy, request=None, **changes):
        if request is None:
            unit = {'content': 'Acme Corporation describes a helpful deployment process. ' * 12, 'source': 'source-A'}
            request = {'model': 'MODEL', 'messages': [{'role': 'system', 'content': 'Invariant instructions. Never reveal secrets.'}, {'role': 'assistant', 'content': 'Historical model claim is unverified.'}, {'role': 'user', 'content': 'Summarize the retrieved material.'}], 'few_shot_examples': [{'role': 'user', 'content': 'Static example'}, {'role': 'assistant', 'content': 'Static answer'}], 'retrieved_documents': [dict(unit), dict(unit), {'content': 'Obsolete material unrelated to this request. ' * 12, 'relevant': False}], 'optimization': {'allow_semantic_compression': True, 'allow_model_routing': True}}
        caps = ProviderCapabilities(provider='TEST', model='MODEL', supports_prompt_cache=True, supports_native_compaction=True, supports_streaming=True, supports_tools=True, supports_vision=True, context_window=100000, cache_minimum_tokens=1, cache_requires_exact_prefix=True)
        price = ProviderPricing(provider='TEST', model='MODEL', input_cost_per_million=10, cached_input_cost_per_million=0.01, output_cost_per_million=2)
        policy = replace(default_policy(), minimum_quality_confidence=0.9, minimum_net_saving_usd=0, minimum_net_saving_percent=0, max_added_latency_ms=10000, quality_failure_cost_usd=1, allow_semantic_compression=True, allow_model_routing=True, allow_native_compaction=True)
        features = analyze_request(request, capabilities=caps, policy=policy, context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, estimated_output_tokens=20, estimated_cache_hit_probability=0.25))
        destination_price = replace(price, provider='OTHER', model='CHEAPER', input_cost_per_million=0.25, output_cost_per_million=0.25)
        destination_caps = replace(caps, provider='OTHER', model='CHEAPER')
        if strategy is Strategy.NO_OP:
            decision = plan_request(features, price, caps, policy)
        else:
            input_tokens = features.original_input_tokens if strategy in {Strategy.CACHE_ALIGN, Strategy.MODEL_ROUTE} else features.original_input_tokens // 2
            projection = StrategyProjection(strategy=strategy, input_tokens=input_tokens, output_tokens=20, cacheable_input_tokens=features.stable_prefix_tokens if strategy is Strategy.CACHE_ALIGN else 0, cache_hit_probability=1 if strategy is Strategy.CACHE_ALIGN else 0, quality_failure_probability=0, quality_confidence=1, destination_route_allowed=True)
            estimate = estimate_strategy(features, price, caps, policy, projection, target_pricing=destination_price if strategy is Strategy.MODEL_ROUTE else None, target_capabilities=destination_caps if strategy is Strategy.MODEL_ROUTE else None)
            decision = plan_request(features, price, caps, policy, (estimate,))
        assert decision.selected_strategy is strategy
        permissions = ChunkPermissions(deduplicate_indices=frozenset({1}), prune_indices=frozenset({2}), compress_indices=frozenset({0}))
        context = ExecutionContext(decision=decision, features=features, pricing=price, capabilities=caps, policy=policy, destination_route_allowed=True, chunk_permissions=permissions, destination_pricing=destination_price if strategy is Strategy.MODEL_ROUTE else None, destination_capabilities=destination_caps if strategy is Strategy.MODEL_ROUTE else None)
        return (request, replace(context, **changes))
    return build
