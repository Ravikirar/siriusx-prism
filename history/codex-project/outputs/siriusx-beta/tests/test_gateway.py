"""Gateway integration uses mock transports and synthetic TEST DATA only."""
from copy import deepcopy
from dataclasses import replace
import json
import httpx
import pytest
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits
from siriusx_optimizer.gateway.budgets import ExecutionBudgets
from fastapi.testclient import TestClient
from siriusx_optimizer import PrivacyStatus, ProviderCapabilities, ProviderPricing, ProviderRegistry, Strategy, default_policy, evaluate_representation
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import GatewayProviders, ProviderHTTP, ProviderRoute
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.strategies import ChunkPermissions, DeduplicateStrategy
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
AUTH = 'Bearer TEST_DATA_FAKE_KEY_DO_NOT_USE'
HEADERS = {'authorization': AUTH}

def payload(**changes):
    return dict(model='MODEL', messages=[{'role': 'system', 'content': 'Keep user instructions.'}, {'role': 'user', 'content': 'नमस्ते दुनिया 🌍 — summarize this code: `x = 50`'}], tools=[{'type': 'function', 'function': {'name': 'lookup', 'parameters': {'type': 'object', 'properties': {'id': {'type': 'string'}}}}}], temperature=0.15, response_format={'type': 'json_object'}, stream=False, vendor_extension={'nested': ['arbitrary', {'enabled': True}]}, optimization={'allow_semantic_compression': True, 'allow_model_routing': True}) | changes
from legacy_fixtures import dedup_candidates as dedup_candidates
from legacy_fixtures import route_candidates as route_candidates
from legacy_fixtures import Fixture_test_gateway_ApprovedEvaluator_28 as ApprovedEvaluator

@pytest.fixture
def gateway_factory():

    def build(*, security=None, candidates=None, evaluator=None, executors=None, handler=None, policy_changes=None, chunk_permissions=None, max_request_bytes=8 * 1024 * 1024, max_response_bytes=16 * 1024 * 1024):
        caps = ProviderCapabilities(provider='TEST', model='MODEL', supports_prompt_cache=True, supports_native_compaction=True, supports_streaming=True, supports_tools=True, supports_vision=True, context_window=1000000, cache_minimum_tokens=1, cache_requires_exact_prefix=True)
        pricing = ProviderPricing(provider='TEST', model='MODEL', input_cost_per_million=10, cached_input_cost_per_million=0.1, output_cost_per_million=2)
        registry = ProviderRegistry()
        registry.register(pricing, caps)
        registry.register(replace(pricing, model='CHEAPER', input_cost_per_million=0.1, output_cost_per_million=0.1), replace(caps, model='CHEAPER'))
        registry.register(replace(pricing, provider='OTHER', model='OTHER_MODEL'), replace(caps, provider='OTHER', model='OTHER_MODEL'))
        providers = GatewayProviders(registry, (ProviderRoute(provider='TEST', model='MODEL', endpoint='https://upstream.invalid/v1/chat/completions'), ProviderRoute(provider='TEST', model='CHEAPER', endpoint='https://upstream.invalid/v1/chat/completions'), ProviderRoute(provider='OTHER', model='OTHER_MODEL', endpoint='https://other.invalid/v1/chat/completions')))
        policy = replace(default_policy(), minimum_net_saving_usd=0, minimum_net_saving_percent=0, max_added_latency_ms=10000, allow_semantic_compression=True, allow_model_routing=True, allow_native_compaction=True, **policy_changes or {})
        security = security if security is not None else SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED, allowed_routes=frozenset({('TEST', 'MODEL'), ('TEST', 'CHEAPER'), ('OTHER', 'OTHER_MODEL')}))
        pipeline = GatewayPipeline(providers, security, policy, candidates=candidates, evaluator=evaluator, executors=executors, estimated_output_tokens=20, destination_supports_structured_output=True, chunk_permissions=chunk_permissions if chunk_permissions is not None else ChunkPermissions(deduplicate_indices=frozenset({1})), callback_supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000)), budgets=ExecutionBudgets(planner_max_ms=3000, optimizer_max_ms=5000, evaluator_max_ms=5000, total_optimization_max_ms=30000))
        observed = []

        async def upstream(request):
            observed.append({'body': request.content, 'authorization': request.headers.get('authorization'), 'url': str(request.url), 'request': request})
            if handler is not None:
                return await handler(request)
            return httpx.Response(200, json={'id': 'TEST_ONLY', 'choices': [{'message': {'role': 'assistant', 'content': 'नमस्ते 🌍'}}]})
        application = create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(upstream)), max_request_bytes=max_request_bytes, max_response_bytes=max_response_bytes)
        return (application, pipeline, observed)
    return build

def test_nonstream_preserves_arbitrary_compatible_fields_and_unicode(gateway_factory):
    app, pipeline, observed = gateway_factory()
    request = payload(extra_vendor_flag='keep', user='opaque-user', tool_choice='auto', seed=50)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=request)
    assert response.status_code == 200 and response.json()['choices'][0]['message']['content'] == 'नमस्ते 🌍'
    assert json.loads(observed[0]['body']) == request
    assert observed[0]['authorization'] == AUTH
    assert 'authorization' not in observed[0]['request'].headers
    assert 'Authorization' not in repr(pipeline.__dict__)

def test_noop_preserves_original_bytes_whitespace_and_extension_order(gateway_factory):
    app, _, observed = gateway_factory()
    body = b'{ "model" : "MODEL", "messages" : [], "vendor" : { "z": 1, "a": 2 } }'
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', content=body, headers=HEADERS)
    assert result.status_code == 200 and observed[0]['body'] == body

def test_large_request(gateway_factory):
    app, _, observed = gateway_factory()
    request = payload(messages=[{'role': 'user', 'content': 'भाषा 🌍 code\n' * 20000}])
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=request)
    assert result.status_code == 200 and json.loads(observed[0]['body']) == request

@pytest.mark.parametrize('body', [b'', b'{', b'[]', b'null', b'{"model":"MODEL"}', b'{"model":"MODEL","messages":"SECRET"}', b'{"model":"MODEL","messages":[],"stream":"true"}', b'{"model":"MODEL","messages":[],"temperature":NaN}', b'{"model":"MODEL","model":"MODEL","messages":[]}', b'{"model":"MODEL","messages":[{"role":"unknown","content":"SECRET"}]}', b'\xff'])
def test_malformed_request_never_reaches_upstream(body, gateway_factory):
    app, _, observed = gateway_factory()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', content=body, headers=HEADERS)
    assert result.status_code == 400 and (not observed) and ('SECRET' not in result.text)

def test_request_limit(gateway_factory):
    app, _, observed = gateway_factory(max_request_bytes=64)
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert result.status_code == 413 and (not observed)

def test_optimizer_crash_raw_fallback_is_byte_identical(gateway_factory):

    def crash(*args):
        raise RuntimeError('SECRET_OPTIMIZER_EXCEPTION')
    app, _, observed = gateway_factory(candidates=crash)
    raw = json.dumps(payload(), ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, content=raw)
    assert result.status_code == 200 and observed[0]['body'] == raw
    assert 'SECRET_OPTIMIZER_EXCEPTION' not in result.text

@pytest.mark.parametrize('setting', ['raw_fallback_allowed', 'fail_open_on_optimizer_error'])
def test_optimizer_crash_respects_frozen_policy(setting, gateway_factory):

    def crash(*args):
        raise RuntimeError('SECRET')
    app, _, observed = gateway_factory(candidates=crash, policy_changes={setting: False})
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert result.status_code == 422 and (not observed)

@pytest.mark.parametrize('mode', ['evaluator_crash', 'quality_fail', 'quality_unknown', 'bad_evaluator_result', 'executor_crash'])
def test_optimization_or_evaluation_failure_returns_original(gateway_factory, mode):
    from legacy_fixtures import Fixture_test_gateway_Evaluator_122 as Evaluator
    from legacy_fixtures import Fixture_test_gateway_Broken_131 as Broken
    app, _, observed = gateway_factory(candidates=dedup_candidates, evaluator=Evaluator(_fixture_mode=mode), executors=(Broken(),) if mode == 'executor_crash' else None)
    unit = {'content': 'Relevant evidence retained verbatim. ' * 20, 'source': 'A'}
    request = payload(retrieved_documents=[unit, deepcopy(unit)])
    raw = json.dumps(request, indent=3).encode()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', content=raw, headers=HEADERS)
    assert result.status_code == 200 and observed[0]['body'] == raw
    assert 'SECRET' not in result.text

def test_planner_executor_evaluator_controller_pipeline(gateway_factory):
    app, _, observed = gateway_factory(candidates=dedup_candidates, evaluator=ApprovedEvaluator())
    unit = {'content': 'Relevant duplicate context. ' * 30, 'source': 'A'}
    request = payload(retrieved_documents=[unit, deepcopy(unit)])
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=request)
    assert result.status_code == 200
    transformed = json.loads(observed[0]['body'])
    assert len(transformed['retrieved_documents']) == 1
    assert {k: v for k, v in transformed.items() if k != 'retrieved_documents'} == {k: v for k, v in request.items() if k != 'retrieved_documents'}

def test_model_routing_preserves_tool_schema_and_extension_fields(gateway_factory):
    app, _, observed = gateway_factory(candidates=route_candidates, chunk_permissions=ChunkPermissions())
    request = payload()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=request)
    assert result.status_code == 200
    transformed = json.loads(observed[0]['body'])
    assert transformed['model'] == 'CHEAPER'
    assert {k: v for k, v in transformed.items() if k != 'model'} == {k: v for k, v in request.items() if k != 'model'}

def test_bypass_skips_crashing_optimizer(gateway_factory):

    def crash(*args):
        pytest.fail('Bypass must not estimate strategies')
    app, _, observed = gateway_factory(candidates=crash)
    raw = json.dumps(payload(), ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', content=raw, headers=HEADERS | {'X-SiriusX-Bypass': 'true'})
    assert result.status_code == 200 and observed[0]['body'] == raw

def test_upstream_timeout_is_sanitized_and_never_retried(gateway_factory, caplog):

    async def handler(request):
        raise httpx.ReadTimeout('SECRET-Authorization-गुप्त-🔐')
    app, _, observed = gateway_factory(handler=handler)
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert result.status_code == 504 and len(observed) == 1
    assert result.json()['error']['code'] == 'UPSTREAM_TIMEOUT'
    assert 'SECRET' not in result.text + caplog.text and AUTH not in result.text + caplog.text
    assert 'authorization' not in observed[0]['request'].headers

@pytest.mark.parametrize('status', [301, 302, 401, 403, 429, 500])
def test_upstream_error_bodies_and_headers_are_not_echoed(status, gateway_factory):

    async def handler(request):
        return httpx.Response(status, text='SECRET_PROVIDER_BODY', headers={'authorization': AUTH, 'set-cookie': 'SECRET_COOKIE', 'location': 'https://forbidden.invalid/?secret=KEY'})
    app, _, observed = gateway_factory(handler=handler)
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert result.status_code == 502 and len(observed) == 1
    assert 'SECRET' not in result.text and 'set-cookie' not in result.headers and ('authorization' not in result.headers)

def test_unknown_model_and_unconfigured_default_are_closed(gateway_factory):
    app, _, observed = gateway_factory()
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers=HEADERS, json=payload(model='UNKNOWN_SECRET_MODEL'))
    assert result.status_code == 403 and (not observed) and ('SECRET' not in result.text)
    with TestClient(create_app()) as client:
        assert client.post('/v1/chat/completions', headers=HEADERS, json=payload()).status_code == 403

def test_tool_call_history_remains_byte_identical(gateway_factory):
    app, _, observed = gateway_factory()
    request = payload(messages=[{'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call_A', 'type': 'function', 'function': {'name': 'lookup', 'arguments': '{"id":"秘密 🌍"}'}}]}, {'role': 'tool', 'tool_call_id': 'call_A', 'content': 'Retrieved evidence'}, {'role': 'user', 'content': 'Use this result.'}])
    raw = json.dumps(request, ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, content=raw)
    assert response.status_code == 200 and observed[0]['body'] == raw

def test_concurrent_authorizations_and_cookies_are_isolated(gateway_factory):
    import anyio

    async def scenario():

        async def handler(request):
            assert 'cookie' not in request.headers
            return httpx.Response(200, json={'ok': True}, headers={'set-cookie': 'SECRET_COOKIE=synthetic; Path=/'})
        app, _, observed = gateway_factory(handler=handler)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://gateway.invalid') as client:

            async def send(index):
                response = await client.post('/v1/chat/completions', headers={'authorization': f'Bearer TEST_DATA_{index}', 'cookie': 'INBOUND_SECRET_COOKIE=synthetic'}, json=payload(request_marker=index))
                assert response.status_code == 200 and 'set-cookie' not in response.headers
            async with anyio.create_task_group() as group:
                for index in range(25):
                    group.start_soon(send, index)
        assert len(observed) == 25
        for item in observed:
            assert item['authorization'] == f"Bearer TEST_DATA_{json.loads(item['body'])['request_marker']}"
            assert 'authorization' not in item['request'].headers
    anyio.run(scenario)
