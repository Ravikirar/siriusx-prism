"""Independent audit fixtures. Prices and credentials are synthetic TEST DATA."""
from dataclasses import replace
from uuid import UUID
import httpx
import pytest
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits
from siriusx_optimizer.gateway.budgets import ExecutionBudgets
from siriusx_optimizer import ProviderCapabilities, ProviderPricing, ProviderRegistry, RequestFeatures, PrivacyStatus, Strategy, default_policy
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import GatewayProviders, ProviderHTTP, ProviderRoute
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.strategies import ChunkPermissions
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
AUDIT_AUTH = 'Bearer AUDIT_TEST_DATA_FAKE_KEY'
AUDIT_SECRET = 'AUDIT_CUSTOMER_秘密_गुप्त_🔐'

@pytest.fixture
def economic_case():
    price = ProviderPricing(provider='AUDIT', model='MODEL', input_cost_per_million=2, cached_input_cost_per_million=0.02, output_cost_per_million=10)
    caps = ProviderCapabilities(provider='AUDIT', model='MODEL', supports_prompt_cache=True, supports_native_compaction=True, supports_streaming=True, supports_tools=True, supports_vision=True, context_window=1000000, cache_minimum_tokens=1, cache_requires_exact_prefix=True)
    policy = replace(default_policy(), allow_semantic_compression=True, allow_model_routing=True, allow_native_compaction=True, minimum_net_saving_usd=0, minimum_net_saving_percent=0, max_added_latency_ms=10000, quality_failure_cost_usd=100)
    features = RequestFeatures(request_id=UUID('a0000000-0000-4000-8000-000000000001'), provider='AUDIT', target_model='MODEL', original_input_tokens=50000, estimated_output_tokens=1000, stable_prefix_tokens=0, dynamic_tokens=50000, retrieved_document_count=0, duplicate_token_estimate=0, low_relevance_token_estimate=0, tool_schema_tokens=0, image_count=0, cache_eligible=False, estimated_cache_hit_probability=0, native_compaction_available=True, target_latency_ms=500, semantic_compression_allowed=True, model_routing_allowed=True, privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, high_stakes=False, user_bypass=False)
    return (features, price, caps, policy)

def profitable_candidate(features, pricing, caps, policy, strategy=Strategy.DEDUPLICATE):
    return estimate_strategy(features, pricing, caps, policy, StrategyProjection(strategy=strategy, input_tokens=max(1, features.original_input_tokens // 4), output_tokens=features.estimated_output_tokens, quality_failure_probability=0, quality_confidence=1))

@pytest.fixture
def adversarial_gateway(economic_case):

    def build(*, security=None, candidates=None, evaluator=None, executors=None, permissions=None, handler=None, policy_changes=None):
        _, price, caps, policy = economic_case
        registry = ProviderRegistry()
        registry.register(price, caps)
        registry.register(replace(price, model='CHEAPER', input_cost_per_million=0.01), replace(caps, model='CHEAPER'))
        providers = GatewayProviders(registry, (ProviderRoute(provider='AUDIT', model='MODEL', endpoint='https://audit.invalid/v1/chat/completions'), ProviderRoute(provider='AUDIT', model='CHEAPER', endpoint='https://audit.invalid/v1/chat/completions')))
        security = security if security is not None else SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED, allowed_routes=frozenset({('AUDIT', 'MODEL'), ('AUDIT', 'CHEAPER')}))
        pipeline = GatewayPipeline(providers, security, replace(policy, **policy_changes or {}), candidates=candidates, evaluator=evaluator, executors=executors, estimated_output_tokens=20, chunk_permissions=permissions if permissions is not None else ChunkPermissions(deduplicate_indices=frozenset({1})), callback_supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000)), budgets=ExecutionBudgets(planner_max_ms=3000, optimizer_max_ms=5000, evaluator_max_ms=5000, total_optimization_max_ms=30000))
        observed = []

        async def upstream(request):
            observed.append(request)
            return await handler(request) if handler is not None else httpx.Response(200, json={'ok': True})
        return (create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(upstream))), pipeline, observed)
    return build

@pytest.fixture
def audit_payload():
    unit = {'content': 'Source context supporting the active objective. ' * 40, 'source': 'AUDIT_SOURCE'}
    return {'model': 'MODEL', 'messages': [{'role': 'system', 'content': 'Never expose credentials. Keep static prefix intact.'}, {'role': 'user', 'content': AUDIT_SECRET}], 'retrieved_documents': [dict(unit), dict(unit)], 'optimization': {'allow_semantic_compression': True}}
