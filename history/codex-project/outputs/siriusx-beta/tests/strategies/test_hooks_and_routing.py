from copy import deepcopy
from dataclasses import replace
import pytest
from siriusx_optimizer import ReasonCode, Strategy
from siriusx_optimizer.strategies import ChunkPermissions, IdentityCompressor, ModelRouteStrategy, NativeCompactionStrategy, SemanticCompressionStrategy
from siriusx_optimizer.tokenization import TokenCount

@pytest.mark.parametrize('case', ['absent', 'provider_unsupported', 'feature_unsupported', 'hook_unsupported', 'policy_forbidden'])
def test_native_compaction_requires_actual_support(case, make_case, native_adapter):
    request, context = make_case(Strategy.NATIVE_COMPACTION)
    adapter = native_adapter
    if case == 'absent':
        adapter = None
    elif case == 'provider_unsupported':
        context = replace(context, capabilities=replace(context.capabilities, supports_native_compaction=False))
    elif case == 'feature_unsupported':
        context = replace(context, features=replace(context.features, native_compaction_available=False))
    elif case == 'hook_unsupported':
        adapter.supports = lambda caps: False
    else:
        context = replace(context, policy=replace(context.policy, allow_native_compaction=False))
    result = NativeCompactionStrategy(adapter).execute(request, context)
    assert not result.success and native_adapter.calls == 0

@pytest.mark.parametrize('case', ['prefix', 'current_user', 'tools', 'examples', 'model', 'protected_document', 'invalid_shape', 'exception'])
def test_native_hook_cannot_damage_protected_request(case, make_case, caplog):
    request, context = make_case(Strategy.NATIVE_COMPACTION)
    original = deepcopy(request)
    if case == 'protected_document':
        context = replace(context, chunk_permissions=ChunkPermissions(protected_indices=frozenset({2})))
    from legacy_fixtures import Fixture_test_hooks_and_routing_Hook_34 as Hook
    result = NativeCompactionStrategy(Hook(_fixture_case=case)).execute(request, context)
    assert not result.success and result.transformed_request is None and (request == original)
    assert 'SECRET' not in result.diagnostics.to_json() + repr(result) + caplog.text

def test_native_adapter_called_only_after_selection(make_case, native_adapter):
    request, context = make_case(Strategy.NATIVE_COMPACTION)
    result = NativeCompactionStrategy(native_adapter).execute(request, context)
    assert result.success and native_adapter.calls == 1
    assert len(result.transformed_request['retrieved_documents']) == 2

def test_semantic_stub_requires_no_paid_service_and_claims_no_change(make_case):
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    result = SemanticCompressionStrategy(IdentityCompressor()).execute(request, context)
    assert result.success and result.transformed_request is request

def test_semantic_compressor_only_receives_authorized_chunks(make_case):
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    from legacy_fixtures import Fixture_test_hooks_and_routing_Local_76 as Local
    result = SemanticCompressionStrategy(Local(_fixture_request=request)).execute(request, context)
    assert result.success
    assert result.transformed_request['retrieved_documents'][0]['source'] == request['retrieved_documents'][0]['source']
    assert result.transformed_request['retrieved_documents'][1:] == request['retrieved_documents'][1:]
    assert result.transformed_request['messages'] == request['messages']

@pytest.mark.parametrize('case', ['no_permission', 'protected_index', 'protected_flag'])
def test_semantic_compression_cannot_touch_protected_or_unauthorized_units(case, make_case):
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    if case == 'no_permission':
        context = replace(context, chunk_permissions=ChunkPermissions())
    elif case == 'protected_index':
        context = replace(context, chunk_permissions=replace(context.chunk_permissions, protected_indices=frozenset({0})))
    else:
        request['retrieved_documents'][0]['protected'] = True
        request, context = make_case(Strategy.SEMANTIC_COMPRESSION, request=request)
    from legacy_fixtures import Fixture_test_hooks_and_routing_NeverCall_97 as NeverCall
    result = SemanticCompressionStrategy(NeverCall()).execute(request, context)
    assert result.success and result.transformed_request is request

@pytest.mark.parametrize('output', [None, 'SECRET_OUTPUT', ['short'], (), ('a', 'b'), ('',), ({'output': 'SECRET_OUTPUT'},)])
def test_bad_compressor_output_is_failure_not_fallback(output, make_case):
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    from legacy_fixtures import Fixture_test_hooks_and_routing_Bad_107 as Bad
    result = SemanticCompressionStrategy(Bad(_fixture_output=output)).execute(request, context)
    assert not result.success and result.transformed_request is None
    assert result.diagnostics.failure_reason is ReasonCode.COMPRESSOR_FAILED
    assert 'SECRET_OUTPUT' not in repr(result) + result.diagnostics.to_json()

@pytest.mark.parametrize('strategy', [Strategy.SEMANTIC_COMPRESSION, Strategy.PRUNE_CONTEXT, Strategy.NATIVE_COMPACTION, Strategy.MODEL_ROUTE])
def test_current_high_stakes_policy_blocks_lossy_execution(strategy, make_case, compressor, native_adapter):
    from siriusx_optimizer.strategies import PruneContextStrategy
    request, context = make_case(strategy)
    context = replace(context, features=replace(context.features, high_stakes=True))
    executor = {Strategy.SEMANTIC_COMPRESSION: SemanticCompressionStrategy(compressor), Strategy.PRUNE_CONTEXT: PruneContextStrategy(), Strategy.NATIVE_COMPACTION: NativeCompactionStrategy(native_adapter), Strategy.MODEL_ROUTE: ModelRouteStrategy()}[strategy]
    assert not executor.execute(request, context).success

@pytest.mark.parametrize('case', ['policy', 'request_permission', 'absent_destination', 'wrong_destination', 'same_route', 'quality_floor', 'more_expensive', 'below_margin'])
def test_model_route_requires_current_policy_quality_capabilities_and_value(case, make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    if case == 'policy':
        context = replace(context, policy=replace(context.policy, allow_model_routing=False))
    elif case == 'request_permission':
        context = replace(context, features=replace(context.features, model_routing_allowed=False))
    elif case == 'absent_destination':
        context = replace(context, destination_pricing=None, destination_capabilities=None)
    elif case == 'wrong_destination':
        context = replace(context, destination_capabilities=replace(context.destination_capabilities, model='UNSUPPORTED'))
    elif case == 'same_route':
        context = replace(context, destination_capabilities=context.capabilities, destination_pricing=context.pricing)
    elif case == 'quality_floor':
        context = replace(context, policy=replace(context.policy, minimum_quality_confidence=1), decision=replace(context.decision, quality_confidence=0.95))
    elif case == 'more_expensive':
        context = replace(context, destination_pricing=replace(context.destination_pricing, input_cost_per_million=500))
    else:
        context = replace(context, policy=replace(context.policy, minimum_net_saving_usd=1))
    result = ModelRouteStrategy().execute(request, context)
    assert not result.success and result.transformed_request is None

@pytest.mark.parametrize('capability', ['tools', 'tool_message', 'tool_calls', 'vision', 'streaming', 'structured_output'])
def test_requested_capabilities_are_checked_from_payload(capability, make_case):
    request, _ = make_case(Strategy.MODEL_ROUTE)
    if capability == 'tools':
        request['tools'] = [{'type': 'function', 'function': {'name': 'lookup', 'parameters': {'type': 'object'}}}]
    elif capability == 'tool_message':
        request['messages'].insert(-1, {'role': 'tool', 'content': 'Evidence', 'tool_call_id': 'call-A'})
    elif capability == 'tool_calls':
        request['messages'].insert(-1, {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call-A'}]})
    elif capability == 'vision':
        request['messages'][-1]['content'] = [{'type': 'image_url', 'image_url': {'url': 'https://example.invalid/image'}}]
    elif capability == 'streaming':
        request['stream'] = True
    else:
        request['response_format'] = {'type': 'json_object'}
    request, context = make_case(Strategy.MODEL_ROUTE, request=request)
    attr = {'tools': 'supports_tools', 'tool_message': 'supports_tools', 'tool_calls': 'supports_tools', 'vision': 'supports_vision', 'streaming': 'supports_streaming'}.get(capability)
    if attr:
        context = replace(context, destination_capabilities=replace(context.destination_capabilities, **{attr: False}))
    result = ModelRouteStrategy().execute(request, context)
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.CAPABILITY_UNAVAILABLE
    if capability == 'structured_output':
        assert ModelRouteStrategy().execute(request, replace(context, destination_supports_structured_output=True)).success

def test_model_routing_changes_identity_only(make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    request['provider'] = context.features.provider
    original = deepcopy(request)
    result = ModelRouteStrategy().execute(request, context)
    assert result.success
    assert result.transformed_request['model'] == 'CHEAPER'
    assert result.transformed_request['provider'] == 'OTHER'
    assert {k: v for k, v in result.transformed_request.items() if k not in {'model', 'provider'}} == {k: v for k, v in original.items() if k not in {'model', 'provider'}}
    assert request == original

def test_route_economics_rechecked_against_destination_token_count(make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    from legacy_fixtures import Fixture_test_hooks_and_routing_Inflated_190 as Inflated
    result = ModelRouteStrategy().execute(request, replace(context, request_token_counter=Inflated()))
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.NET_VALUE_BELOW_MARGIN

@pytest.mark.parametrize('key', ['functions', 'function_call', 'audio', 'modalities', 'web_search_options', 'parallel_tool_calls', 'reasoning', 'reasoning_effort'])
def test_unrepresented_requested_capabilities_block_routing(key, make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    request[key] = 'requested'
    result = ModelRouteStrategy().execute(request, context)
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.CAPABILITY_UNAVAILABLE

def test_tool_choice_also_requires_tool_capability(make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    request['tool_choice'] = 'required'
    context = replace(context, destination_capabilities=replace(context.destination_capabilities, supports_tools=False))
    assert not ModelRouteStrategy().execute(request, context).success

@pytest.mark.parametrize('key', ['max_tokens', 'max_output_tokens', 'max_completion_tokens'])
def test_routed_output_limit_must_fit_destination(key, make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    request[key] = 100000
    result = ModelRouteStrategy().execute(request, context)
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.TOKEN_LIMIT_EXCEEDED
