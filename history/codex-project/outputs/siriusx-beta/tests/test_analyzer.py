"""In-memory request fixtures; no provider calls or persistent prompt storage."""
from copy import deepcopy
from dataclasses import fields, replace
import builtins
import hashlib
import logging
from pathlib import Path
import pytest
from siriusx_optimizer import AnalysisContext, AnalysisError, FunctionTokenCounter, HeuristicTokenCounter, PrivacyStatus, ProviderCapabilities, RequestFeatures, StructureConfig, TokenCount, analyze_request, default_policy, inspect_structure
from siriusx_optimizer.economics import baseline_cost
from siriusx_optimizer.pricing import PricingSchedule
from siriusx_optimizer.provider_registry import ProviderRegistry

def caps(**changes):
    values = dict(provider='TEST-PROVIDER', model='TEST-MODEL', supports_prompt_cache=True, supports_native_compaction=True, supports_streaming=True, supports_tools=True, supports_vision=True, context_window=200000, cache_minimum_tokens=100, cache_requires_exact_prefix=True)
    values.update(changes)
    return ProviderCapabilities(**values)

def analyze(payload, **options):
    values = dict(capabilities=caps(), policy=default_policy(), context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, estimated_output_tokens=100))
    values.update(options)
    return analyze_request(payload, **values)

@pytest.mark.parametrize('text', ['Explain caching and context.', 'हिंदी में समझाइए।', '😀 👨\u200d👩\u200d👧\u200d👦 🚀', '```python\ndef f(x):\n    return x + 1\n```'])
def test_multilingual_and_code_are_metadata_only(text):
    request = {'messages': [{'role': 'user', 'content': text}]}
    result = analyze(request)
    assert result.original_input_tokens > 0
    assert result.stable_prefix_tokens == 0
    assert result.dynamic_tokens == result.original_input_tokens
    assert result.chat_turn_count == 1
    assert not result.tokenizer_exact and result.tokenizer_confidence < 1
    assert text not in result.to_json()

def test_large_static_prefix_and_late_system_are_not_rewritten():
    request = {'messages': [{'role': 'system', 'content': 'invariant rules ' * 1000}, {'role': 'user', 'content': 'dynamic question'}, {'role': 'system', 'content': 'later rules cannot be an initial prefix'}]}
    original = deepcopy(request)
    result = analyze(request)
    assert result.cache_eligible and result.stable_prefix_reusable
    assert result.stable_prefix_tokens > 100
    assert result.dynamic_tokens > 0
    assert result.stable_prefix_tokens + result.dynamic_tokens == result.original_input_tokens
    assert request == original
    assert result.estimated_cache_hit_probability == 0

def test_dynamic_system_metadata_prevents_prefix_reuse():
    result = analyze({'messages': [{'role': 'system', 'content': 'volatile instructions ' * 100, 'static': False}, {'role': 'user', 'content': 'question'}]})
    assert result.stable_prefix_tokens == 0 and (not result.cache_eligible)

def test_tools_and_explicit_few_shots_are_potential_prefix_only_with_adapter_layout():
    request = {'tools': [{'type': 'function', 'function': {'name': 'lookup', 'description': 'stable tool description', 'parameters': {'type': 'object', 'properties': {'city': {'type': 'string'}}}}}], 'few_shot_examples': [{'role': 'user', 'content': 'example question'}, {'role': 'assistant', 'content': 'example answer'}], 'messages': [{'role': 'user', 'content': 'current question'}]}
    before = deepcopy(request)
    result = analyze(request, structure_config=StructureConfig(tools_before_messages=True), capabilities=caps(cache_minimum_tokens=1))
    assert result.tool_schema_tokens > 0 and result.stable_prefix_tokens >= result.tool_schema_tokens
    assert result.chat_turn_count == 1 and result.cache_eligible
    assert request == before
    default_layout = analyze({'tools': request['tools'], 'messages': request['messages']})
    assert default_layout.tool_schema_tokens > 0 and default_layout.stable_prefix_tokens == 0

def test_static_user_assistant_messages_and_explicit_dynamic_example():
    request = {'messages': [{'role': 'user', 'content': 'static question', 'static': True}, {'role': 'assistant', 'content': 'static answer', 'static': True}, {'role': 'user', 'content': 'actual question'}]}
    assert analyze(request).stable_prefix_tokens > 0
    request = {'few_shot_examples': [{'role': 'user', 'content': 'dynamic example', 'static': False}], 'messages': [{'role': 'system', 'content': 'later system'}]}
    assert analyze(request).stable_prefix_tokens == 0

def test_long_history_counts_user_turns_not_role_messages():
    messages = [{'role': 'system', 'content': 'fixed rules'}]
    for _ in range(250):
        messages.extend([{'role': 'user', 'content': 'question'}, {'role': 'assistant', 'content': 'answer'}])
    result = analyze({'messages': messages})
    assert result.chat_turn_count == 250
    assert result.original_input_tokens > result.stable_prefix_tokens > 0

def test_duplicate_rag_chunks_count_extra_exact_copies_only():
    chunk = 'Repeated retrieved evidence.'
    counter = HeuristicTokenCounter()
    request = {'messages': [{'role': 'user', 'content': 'question'}], 'retrieved_documents': [{'content': chunk}, {'content': chunk}, {'content': chunk}, {'content': chunk + ' '}, {'content': 'Different evidence'}, {'content': ''}, {'content': ''}]}
    before = deepcopy(request)
    result = analyze(request)
    assert result.retrieved_document_count == 7
    assert result.duplicate_token_estimate == 2 * counter.count(chunk).estimated_token_count
    assert result.low_relevance_token_estimate == 0
    assert request == before

def test_repeated_chat_instructions_are_not_flagged_as_disposable_duplicates():
    result = analyze({'messages': [{'role': 'user', 'content': 'must not change the number 50'}] * 3})
    assert result.duplicate_token_estimate == 0

def test_low_relevance_requires_explicit_false_annotation():
    result = analyze({'messages': [], 'retrieved_documents': [{'content': 'candidate for pruning', 'relevant': False}, {'content': 'unknown relevance', 'relevance_score': 0}, {'content': 'known relevant', 'relevant': True}]})
    assert result.low_relevance_token_estimate == HeuristicTokenCounter().count('candidate for pruning').estimated_token_count

@pytest.mark.parametrize('messages', [[], [{'role': 'user', 'content': ''}], [{'role': 'assistant', 'content': None}], [{'role': 'user', 'content': []}]])
def test_empty_messages_and_arrays_have_only_framing_estimates(messages):
    result = analyze({'messages': messages})
    assert result.original_input_tokens >= 0
    assert not result.cache_eligible
    assert not result.tokenizer_exact

def test_system_property_is_prefix_material():
    result = analyze({'system': 'invariant ' * 100, 'messages': [{'role': 'user', 'content': 'hello'}]})
    assert result.cache_eligible and result.stable_prefix_tokens > 0

def test_cache_capabilities_threshold_and_supplied_probability():
    request = {'messages': [{'role': 'system', 'content': 'large prefix ' * 100}]}
    context = AnalysisContext(estimated_cache_hit_probability=0.8)
    enabled = analyze(request, context=context)
    assert enabled.cache_eligible and enabled.estimated_cache_hit_probability == 0.8
    for cap in (caps(cache_minimum_tokens=10000), caps(supports_prompt_cache=False, cache_minimum_tokens=0, cache_requires_exact_prefix=False)):
        result = analyze(request, context=context, capabilities=cap)
        assert not result.cache_eligible and result.estimated_cache_hit_probability == 0
    assert enabled.privacy_status is PrivacyStatus.UNKNOWN
    assert not enabled.original_route_allowed

def test_multimodal_urls_and_base64_are_never_tokenized_or_exposed():
    secret = 'SECRET_IMAGE_BASE64_397482'
    request = {'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': 'Describe images'}, {'type': 'image_url', 'image_url': {'url': 'https://private.example/SECRET_SIGNED_URL_83742'}}, {'type': 'input_image', 'file_id': 'private-file-id'}, {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': secret}}]}]}
    from legacy_fixtures import Fixture_test_analyzer_local_count_162 as local_count
    result = analyze(request, token_counter=FunctionTokenCounter(local_count, exact=True))
    assert result.image_count == 3
    assert result.tokenizer_confidence <= 0.1 and (not result.tokenizer_exact)
    assert result.original_input_tokens >= 3 * 1024
    assert secret not in result.to_json()

def test_exact_text_tokenizer_does_not_claim_exact_provider_request_count():
    result = analyze({'messages': [{'role': 'user', 'content': 'hello'}]}, token_counter=FunctionTokenCounter(len, exact=True))
    assert result.original_input_tokens == 5 + 4 + 3 + 3
    assert not result.tokenizer_exact and result.tokenizer_confidence == 0.95

def test_assistant_tool_calls_and_tool_results_are_counted_but_never_stable():
    request = {'messages': [{'role': 'assistant', 'content': None, 'static': True, 'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {'name': 'lookup', 'arguments': '{"x":1}'}}]}, {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'result', 'static': True}]}
    result = analyze(request)
    assert result.original_input_tokens > 20 and result.stable_prefix_tokens == 0

def test_request_policy_flags_are_intersections_and_bypass_wins():
    request = {'messages': [], 'optimization': {'high_stakes': True, 'bypass': False, 'allow_semantic_compression': True, 'allow_model_routing': True}}
    policy = replace(default_policy(), allow_semantic_compression=True, allow_model_routing=True)
    assert not analyze(request).semantic_compression_allowed
    result = analyze(request, policy=policy)
    assert result.high_stakes and result.semantic_compression_allowed and result.model_routing_allowed
    request['optimization']['bypass'] = True
    result = analyze(request, policy=policy)
    assert result.user_bypass and (not result.semantic_compression_allowed) and (not result.model_routing_allowed)
    assert not analyze({'messages': []}, policy=policy).semantic_compression_allowed

def test_payload_cannot_grant_privacy_or_route_permissions():
    request = {'messages': [], 'privacy_status': 'ALLOWED', 'original_route_allowed': True, 'optimization': {'privacy_status': 'ALLOWED', 'allow_semantic_compression': True}}
    result = analyze_request(request, capabilities=caps(), policy=replace(default_policy(), allow_semantic_compression=True))
    assert result.privacy_status is PrivacyStatus.UNKNOWN and (not result.original_route_allowed)
    assert not result.semantic_compression_allowed

@pytest.mark.parametrize('payload', [None, [], {}, {'messages': 'secret'}, {'messages': ['secret']}, {'messages': [{'role': 'unknown', 'content': 'secret'}]}, {'messages': [{'role': 'user'}]}, {'messages': [{'role': 'user', 'content': 42}]}, {'messages': [{'role': 'user', 'content': [{'type': 'audio', 'data': 'secret'}]}]}, {'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': None}]}]}, {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {}}]}]}, {'messages': [], 'tools': 'secret'}, {'messages': [], 'tools': ['secret']}, {'messages': [], 'retrieved_documents': [{'content': None}]}, {'messages': [], 'retrieved_documents': [{'content': 'secret', 'relevant': 'false'}]}, {'messages': [], 'optimization': {'bypass': 'true'}}, {'messages': [], 'system': []}, {'messages': [], 'model': 'OTHER-MODEL'}])
def test_malformed_payloads_raise_sanitized_errors(payload):
    with pytest.raises(AnalysisError) as caught:
        analyze(payload)
    assert 'secret' not in str(caught.value)
    assert caught.value.__context__ is None and caught.value.__cause__ is None

def test_secret_serialization_and_metadata_field_allowlist():
    secrets = ['SECRET_SYSTEM_293849', 'SECRET_USER_728493', 'SECRET_ASSISTANT_102938', 'SECRET_DOC_483729', 'SECRET_APIKEY_932847', 'SECRET_TOOL_493827']
    request = {'api_key': secrets[4], 'messages': [{'role': 'system', 'content': secrets[0]}, {'role': 'user', 'content': secrets[1]}, {'role': 'assistant', 'content': secrets[2]}], 'retrieved_documents': [{'content': secrets[3]}], 'tools': [{'description': secrets[5]}]}
    result = analyze(request)
    serialized = result.to_json()
    assert all((secret not in serialized and secret not in repr(result) for secret in secrets))
    assert set(result.to_dict()) == {field.name for field in fields(RequestFeatures)}
    assert all((not isinstance(value, (dict, list, tuple)) for value in result.to_dict().values()))
    assert RequestFeatures.from_json(serialized) == result

def test_analyzer_has_no_disk_logging_or_digest_side_effects(monkeypatch, capsys, caplog):

    def forbidden(*args, **kwargs):
        pytest.fail('Analyzer attempted persistence, logging, or hashing')
    for target, name in ((builtins, 'open'), (Path, 'write_text'), (Path, 'write_bytes'), (logging.Logger, '_log'), (hashlib, 'sha256'), (hashlib, 'sha1'), (hashlib, 'md5')):
        monkeypatch.setattr(target, name, forbidden)
    result = analyze({'messages': [{'role': 'user', 'content': 'SECRET_SIDE_EFFECT_39482'}], 'retrieved_documents': [{'content': 'SECRET_DOC_47382'}] * 2})
    assert result.duplicate_token_estimate > 0
    captured = capsys.readouterr()
    assert captured.out == '' and captured.err == '' and (not caplog.records)

def test_analyzer_error_does_not_retain_raw_frames_or_plugin_exception():

    def exploding(text):
        raise RuntimeError('SECRET_ERROR_79382 ' + text)
    with pytest.raises(AnalysisError) as caught:
        analyze({'messages': [{'role': 'user', 'content': 'SECRET_INPUT_73482'}]}, token_counter=FunctionTokenCounter(exploding, exact=True))
    assert 'SECRET' not in str(caught.value)
    assert caught.value.__context__ is None
    tb = caught.value.__traceback__
    while tb:
        if tb.tb_frame.f_code.co_name == 'analyze_request':
            assert 'request' not in tb.tb_frame.f_locals and 'token_counter' not in tb.tb_frame.f_locals
        assert tb.tb_frame.f_code.co_name not in {'_analyze', '_inspect_structure', 'exploding'}
        tb = tb.tb_next

def test_analysis_does_not_keep_history_across_calls_and_ids_are_random():
    a = analyze({'messages': [{'role': 'system', 'content': 'prefix ' * 100}]})
    b = analyze({'messages': []})
    c = analyze({'messages': []})
    assert a.request_id != b.request_id != c.request_id
    assert b.stable_prefix_tokens == 0 and b.chat_turn_count == 0

def test_metadata_integrates_with_economic_baseline():
    capabilities = caps()
    result = analyze({'messages': [{'role': 'user', 'content': 'hello'}]}, capabilities=capabilities)
    registry = ProviderRegistry()
    registry.register(PricingSchedule(provider=capabilities.provider, model=capabilities.model, input_cost_per_million='2', cached_input_cost_per_million='0.2', output_cost_per_million='10'), capabilities)
    assert baseline_cost(result, registry).total_cost > 0

def test_structure_inspection_exposes_aggregates_only():
    result = inspect_structure({'messages': [{'role': 'user', 'content': 'SECRET_STRUCTURE_482739'}]}, HeuristicTokenCounter())
    assert 'SECRET' not in repr(result)
    assert all((type(getattr(result, field.name)) in (int, float, bool) for field in fields(result)))

@pytest.mark.parametrize('changes', [{'message_overhead_tokens': -1}, {'image_tokens_per_image': True}, {'tools_before_messages': 'yes'}])
def test_structure_configuration_validated(changes):
    with pytest.raises((TypeError, ValueError)):
        StructureConfig(**changes)

def test_unsupported_counter_return_and_trusted_flag_validation():
    from legacy_fixtures import Fixture_test_analyzer_BadCounter_301 as BadCounter
    with pytest.raises(AnalysisError):
        analyze({'messages': [{'role': 'user', 'content': 'hello'}]}, token_counter=BadCounter())
    with pytest.raises(AnalysisError):
        analyze({'messages': [], 'optimization': {'high_stakes': 'bad'}}, context=AnalysisContext(high_stakes=True))

def test_new_metadata_validation_and_backward_compatible_defaults():
    f = analyze({'messages': []})
    old_payload = f.to_dict()
    for key in ('chat_turn_count', 'tokenizer_confidence', 'tokenizer_exact', 'stable_prefix_reusable'):
        del old_payload[key]
    decoded = RequestFeatures.from_dict(old_payload)
    assert decoded.chat_turn_count == 0 and decoded.tokenizer_confidence == 0
    with pytest.raises(ValueError):
        replace(f, tokenizer_exact=True, tokenizer_confidence=0.5)
    with pytest.raises(ValueError):
        replace(f, chat_turn_count=-1)

def test_empty_base64_image_source_rejected():
    with pytest.raises(AnalysisError):
        analyze({'messages': [{'role': 'user', 'content': [{'type': 'image', 'source': {'type': 'base64', 'data': ''}}]}]})
