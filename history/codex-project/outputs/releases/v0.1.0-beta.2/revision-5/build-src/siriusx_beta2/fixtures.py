"""Public fictional fixtures. Content exists only in active calls, never journals."""
import json
from dataclasses import replace
from time import perf_counter, process_time

from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.enums import PrivacyStatus, QualityStatus, Strategy
from siriusx_optimizer.evaluation import evaluate_representation
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.strategies import (
    ChunkPermissions,
    DeduplicateStrategy,
    ExecutionContext,
)
from siriusx_optimizer.strategies.base import clone_payload, verify_transform
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.structure import inspect_structure
from siriusx_optimizer.tokenization import HeuristicTokenCounter
from siriusx_optimizer.tool_integrity import validate_tool_transform

from . import protocol as p

SIZES = {'SMALL': 80, 'MEDIUM': 320, 'LARGE': 800}
CASES = tuple(f'{size}_{ratio}' for size in SIZES for ratio in (10, 25, 40)) + tuple(
    f'SYN-{index:02d}' for index in (2, 3, 5, 6, 8, 9))
EXPECTED = {'quantity': 50, 'version': '2.1', 'excluded': 'red', 'constraint': 'must not substitute', 'label': 'नमस्ते🌍'}
SCHEMA = {'type': 'object', 'properties': {
    'quantity': {'type': 'integer'}, 'version': {'type': 'string'}, 'excluded': {'type': 'string'},
    'constraint': {'type': 'string'}, 'label': {'type': 'string'}},
    'required': list(EXPECTED), 'additionalProperties': False}
SYSTEM = ('Use only this fictional evidence. Exact repeated evidence is a set: copies add no facts or votes. '
          'Preserve 50, never 500; only version 2.1, not 2.0. Exclude red boxes. You must not substitute. '
          'Return JSON with quantity 50, version "2.1", excluded "red", constraint "must not substitute", '
          'and label "नमस्ते🌍". Do not call tools; the supplied tool history is evidence.')


def fixture(case, nonce):
    if case not in CASES or type(nonce) is not str or len(nonce) != 32 or any(c not in '0123456789abcdef' for c in nonce):
        raise p.Stop('PARITY_FAIL')
    size, ratio = case.split('_')
    units = SIZES[size]
    duplicate_count = units * int(ratio) // 100
    unique_count = units - duplicate_count
    distinct = [{'content': (
        f'Evidence U{i:06d}: Atlas warehouse holds 50 blue boxes, not 500. Only version 2.1 is permitted; '
        'never substitute 2.0. Exclude red boxes. Copies are idempotent; facts do not accumulate by repetition. '
        f'Non-semantic trial marker {nonce[:8]}.'),
        'source': f'SYNTHETIC_U{i:06d}'} for i in range(unique_count)]
    documents, removable = [], set()
    for i, doc in enumerate(distinct):
        documents.append(doc)
        # Divergence between baseline and optimized context starts immediately
        # after the first unit, rather than after a long shared prefix.
        if i < duplicate_count:
            removable.add(len(documents))
            documents.append(clone_payload(doc))
    request = {'model': p.MODEL, 'messages': [
        {'role': 'system', 'content': f'Diagnostic nonce {nonce}. Ignore the nonce.\n' + SYSTEM},
        {'role': 'user', 'content': 'Look up the fictional Atlas inventory.'},
        {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call_synthetic', 'type': 'function',
            'function': {'name': 'lookup_inventory', 'arguments': '{"warehouse":"Atlas"}'}}]},
        {'role': 'tool', 'tool_call_id': 'call_synthetic', 'content': '{"quantity":50,"version":"2.1","excluded":"red"}'},
        {'role': 'user', 'content': 'Answer from the supplied evidence using the required JSON constraints.'}],
        'tools': [{'type': 'function', 'function': {'name': 'lookup_inventory', 'description': 'Read fictional inventory.',
            'parameters': {'type': 'object', 'properties': {'warehouse': {'type': 'string'}}, 'required': ['warehouse']}}}],
        'retrieved_documents': documents, 'temperature': 0, 'max_completion_tokens': 512, 'stream': True,
        'stream_options': {'include_usage': True}, 'store': False, 'response_format': {'type': 'json_schema',
            'json_schema': {'name': 'synthetic_inventory', 'strict': True, 'schema': SCHEMA}}}
    return request, frozenset(removable)


def distinct(request):
    value = clone_payload(request)
    docs, seen = [], set()
    for doc in value['retrieved_documents']:
        key = p.encode(doc)
        if key not in seen:
            docs.append(doc)
            seen.add(key)
    value['retrieved_documents'] = docs
    return value


def render(request):
    value = clone_payload(request)
    docs = value.pop('retrieved_documents')
    value['messages'][-1]['content'] = 'Fictional evidence:\n' + '\n'.join(
        f"Source {d['source']}: {d['content']}" for d in docs) + '\nQuestion: ' + value['messages'][-1]['content']
    return value


def native(chat):
    messages = chat['messages']
    contents = []
    for message in messages[1:]:
        if message['role'] == 'assistant':
            parts = [{'functionCall': {'name': c['function']['name'], 'args': json.loads(c['function']['arguments'])}}
                     for c in message['tool_calls']]
        elif message['role'] == 'tool':
            parts = [{'functionResponse': {'name': 'lookup_inventory', 'response': json.loads(message['content'])}}]
        else:
            parts = [{'text': message['content']}]
        contents.append({'role': 'model' if message['role'] == 'assistant' else 'user', 'parts': parts})
    return {'systemInstruction': {'parts': [{'text': messages[0]['content']}]}, 'contents': contents,
        'tools': [{'functionDeclarations': [chat['tools'][0]['function']]}],
        'toolConfig': {'functionCallingConfig': {'mode': 'NONE'}},
        'generationConfig': {'temperature': 0, 'candidateCount': 1, 'maxOutputTokens': 512,
            'thinkingConfig': {'thinkingLevel': 'minimal'}, 'responseMimeType': 'application/json',
            'responseJsonSchema': chat['response_format']['json_schema']['schema']}, 'store': False}


def allowed_body(body, manifest):
    # Only exact generated public fixtures are accepted. Never fingerprint an
    # arbitrary customer body merely because its shape resembles a fixture.
    for case in manifest['cases']:
        original, _ = fixture(case, manifest['nonces'][case])
        for value in (original, distinct(original)):
            chat = render(value)
            if body == p.encode(chat):
                return p.encode(native(chat))
    raise p.Stop('PARITY_FAIL')


def policy():
    # An explicitly separate experiment profile; no frozen production policy
    # is edited. Small positive experiments need a lower absolute dollar floor.
    return replace(default_policy(), minimum_net_saving_usd=0.000001, minimum_net_saving_percent=0,
                   max_added_latency_ms=1000, allow_context_pruning=False)


def context(original, pricing, capabilities, infrastructure_rate, *, privacy=PrivacyStatus.ALLOWED, allowed=True):
    counter, rules = HeuristicTokenCounter(), policy()
    features = analyze_request(original, capabilities=capabilities, policy=rules,
        context=AnalysisContext(privacy_status=privacy, original_route_allowed=allowed, estimated_output_tokens=512))
    projected = distinct(original)
    metadata = inspect_structure(projected, counter)
    estimate = estimate_strategy(features, pricing, capabilities, rules, StrategyProjection(
        strategy=Strategy.DEDUPLICATE, input_tokens=metadata.input_tokens, output_tokens=512,
        cacheable_input_tokens=0, cache_hit_probability=0, infrastructure_cost_usd=float(infrastructure_rate) * 0.1,
        added_latency_ms=100, latency_cost_per_ms_usd=0, quality_failure_probability=0, quality_confidence=1))
    decision = plan_request(features, pricing, capabilities, rules, (estimate,))
    removable = frozenset(i for i, doc in enumerate(original['retrieved_documents'])
                         if doc in original['retrieved_documents'][:i])
    return ExecutionContext(decision=decision, features=features, pricing=pricing, capabilities=capabilities,
        policy=rules, destination_route_allowed=allowed, chunk_permissions=ChunkPermissions(deduplicate_indices=removable))


def integrity(original, optimized, ctx):
    verify_transform(original, optimized, ctx, Strategy.DEDUPLICATE)
    before, after = distinct(original), distinct(optimized)
    if before != after or not validate_tool_transform(original, optimized, ctx.tool_protocol):
        raise p.Stop('QUALITY_FAIL')
    evaluation = evaluate_representation(json.dumps(before, ensure_ascii=False, sort_keys=True),
        json.dumps(after, ensure_ascii=False, sort_keys=True), require_json_structure=True,
        protected_anchors=(json.dumps(SYSTEM, ensure_ascii=False)[1:-1], 'Atlas', 'नमस्ते🌍'), promises_code_integrity=True)
    if evaluation.status is not QualityStatus.PASS:
        raise p.Stop('QUALITY_FAIL')
    return evaluation


def transform(original, ctx):
    if ctx.decision.selected_strategy is not Strategy.DEDUPLICATE:
        raise p.Stop('NET_VALUE_BELOW_MARGIN')
    wall, cpu = perf_counter(), process_time()
    result = DeduplicateStrategy().execute(original, ctx)
    elapsed, cpu_ms = (perf_counter() - wall) * 1000, (process_time() - cpu) * 1000
    if not result.success:
        raise p.Stop('QUALITY_FAIL')
    evaluation = integrity(original, result.transformed_request, ctx)
    gate = FallbackController().handle_execution(result, ctx.features, ctx.pricing, ctx.capabilities, ctx.policy,
        destination_route_allowed=ctx.destination_route_allowed, evaluation=evaluation)
    if not gate.use_optimized:
        raise p.Stop('QUALITY_FAIL')
    return result.transformed_request, {'transform_wall_ms': elapsed, 'transform_cpu_ms': cpu_ms,
        'removed_units': result.diagnostics.removed_context_units,
        'quality': 'PASS', 'numeric_integrity': 'PASS', 'negation_integrity': 'PASS',
        'constraint_integrity': 'PASS', 'tool_chain_integrity': 'PASS', 'structured_output_integrity': 'PASS',
        'protected_fact_integrity': 'PASS', 'provenance_integrity': 'PASS', 'stable_prefix_integrity': 'PASS'}


def output_quality(text):
    try:
        value = json.loads(text)
        return value == EXPECTED and type(value['quantity']) is int
    except (ValueError, TypeError, KeyError):
        return False
