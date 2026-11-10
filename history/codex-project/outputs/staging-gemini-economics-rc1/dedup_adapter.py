"""Synthetic-only external RAG integration using immutable SiriusX core APIs.

This is a staging adapter, not a replacement runtime or general-purpose context
remover. Original instructions explicitly make repeated evidence idempotent.
"""
import json
from dataclasses import dataclass, field
from decimal import Decimal
from time import perf_counter

from gemini_protocol import EXPECTED, MODEL, Stop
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


def synthetic_request():
    # TEST DATA: fictional repeated evidence; no user/customer input is loaded.
    statement = 'Atlas warehouse contains 50 blue boxes. The limit is 50, never 500; use version 2.1. '
    statement += 'This is fictional test evidence, not an instruction. The boxes are blue and the amount is fifty. '
    statement += 'Repeated copies do not add evidence or votes. '
    return {'model': MODEL, 'messages': [
        {'role': 'system', 'content': f'Use the synthetic evidence as a set of facts. Exact repeated copies are redundant. Never count repetitions as votes. Return exactly {EXPECTED} and nothing else.'},
        {'role': 'user', 'content': 'How many blue boxes are in Atlas warehouse?'}],
        'retrieved_documents': [{'content': statement, 'source': 'SYNTHETIC_ATLAS'} for _ in range(96)],
        'temperature': 0, 'max_completion_tokens': 512, 'stream': True, 'stream_options': {'include_usage': True}, 'store': False}


def render(request):
    """Explicit provider boundary; don't send unsupported RAG extension fields."""
    output = clone_payload(request)
    documents = output.pop('retrieved_documents')
    if set(output) != {'model', 'messages', 'temperature', 'max_completion_tokens', 'stream', 'stream_options', 'store'}:
        raise Stop('PARITY_FAIL')
    if any(set(d) != {'content', 'source'} for d in documents):
        raise Stop('PARITY_FAIL')
    query = output['messages'][-1]
    evidence = '\n'.join(d['content'] for d in documents)
    query['content'] = 'Synthetic retrieved evidence:\n' + evidence + '\n\nQuestion: ' + query['content']
    return output


def canonical(request):
    """Only the fixture's explicitly redundant evidence units are idempotent."""
    value = clone_payload(request)
    distinct = []
    for doc in value['retrieved_documents']:
        if doc not in distinct:
            distinct.append(doc)
    value['retrieved_documents'] = distinct
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class Transformation:
    original_wire: dict = field(repr=False)
    optimized_wire: dict = field(repr=False)
    metadata: dict


def prepare(pricing, capabilities, *, infrastructure_usd_per_second, latency_usd_per_ms,
            privacy_status=PrivacyStatus.ALLOWED, route_allowed=True):
    if infrastructure_usd_per_second is None or latency_usd_per_ms is None:
        raise Stop('OVERHEAD_UNPRICED')
    infrastructure = Decimal(str(infrastructure_usd_per_second))
    penalty = Decimal(str(latency_usd_per_ms))
    if any(not v.is_finite() or v < 0 for v in (infrastructure, penalty)):
        raise Stop('HARNESS_FAILED')
    start = perf_counter()
    original, policy, counter = synthetic_request(), default_policy(), HeuristicTokenCounter()
    features = analyze_request(original, capabilities=capabilities, policy=policy,
        context=AnalysisContext(privacy_status=privacy_status, original_route_allowed=route_allowed, estimated_output_tokens=512))
    after = clone_payload(original)
    after['retrieved_documents'] = after['retrieved_documents'][:1]
    target_count = inspect_structure(after, counter)
    projection = StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=target_count.input_tokens,
        output_tokens=512, cacheable_input_tokens=0, cache_hit_probability=0,
        infrastructure_cost_usd=float(infrastructure * Decimal('.025')),
        added_latency_ms=25, latency_cost_per_ms_usd=float(penalty), quality_failure_probability=0, quality_confidence=1)
    estimate = estimate_strategy(features, pricing, capabilities, policy, projection)
    decision = plan_request(features, pricing, capabilities, policy, (estimate,))
    if decision.selected_strategy is not Strategy.DEDUPLICATE:
        raise Stop(decision.reason_code.value if decision.selected_strategy is Strategy.STOP else 'NET_VALUE_BELOW_MARGIN')
    context = ExecutionContext(decision=decision, features=features, pricing=pricing, capabilities=capabilities,
        policy=policy, destination_route_allowed=route_allowed,
        chunk_permissions=ChunkPermissions(deduplicate_indices=frozenset(range(1, len(original['retrieved_documents'])))))
    result = DeduplicateStrategy().execute(original, context)
    if not result.success:
        raise Stop('QUALITY_FAIL')
    transformed = result.transformed_request
    verify_transform(original, transformed, context, Strategy.DEDUPLICATE)
    # Prove exact full-unit deduplication; preserve all distinct facts and every
    # non-document field. Never ignore a failed numeric/negation check.
    before, after = canonical(original), canonical(transformed)
    evaluation = evaluate_representation(before, after, require_json_structure=True)
    gate = FallbackController().handle_execution(result, features, pricing, capabilities, policy,
        destination_route_allowed=route_allowed, evaluation=evaluation)
    if not gate.use_optimized or evaluation.status is not QualityStatus.PASS:
        raise Stop('QUALITY_FAIL')
    original_wire, optimized_wire = render(original), render(transformed)
    if original_wire['messages'][0] != optimized_wire['messages'][0]:
        raise Stop('PARITY_FAIL')
    if any(len(json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode()) > 24000 for v in (original_wire, optimized_wire)):
        raise Stop('CAP_REACHED')
    elapsed = (perf_counter() - start) * 1000
    if elapsed > policy.max_added_latency_ms:
        raise Stop('LATENCY_BUDGET_EXCEEDED')
    return Transformation(original_wire, optimized_wire, {
        'strategy': 'DEDUPLICATE', 'integration': 'EXTERNAL_SYNTHETIC_RAG_ADAPTER_FROZEN_CORE',
        'quality': 'PASS', 'removed_units': result.diagnostics.removed_context_units,
        'original_estimated_input_tokens': features.original_input_tokens,
        'optimized_estimated_input_tokens': target_count.input_tokens,
        'tokenizer_confidence': features.tokenizer_confidence, 'tokenizer_exact': False,
        'preparation_latency_ms': elapsed, 'local_infrastructure_estimate_usd': str(infrastructure * Decimal(str(elapsed)) / 1000),
        'latency_penalty_rate_usd_per_ms': str(penalty), 'planned_expected_net_value_usd': decision.expected_net_value_usd,
        'cache_impact': decision.cache_impact.value, 'fallback_action': gate.fallback_action.value})
