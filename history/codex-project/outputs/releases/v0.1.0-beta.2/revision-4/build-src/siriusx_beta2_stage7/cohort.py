"""Closed public synthetic data. Generated in memory, never customer ingress."""
import json
from dataclasses import replace

from siriusx_beta2 import fixtures as f
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.contracts import ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.strategies import ChunkPermissions, ExecutionContext
from siriusx_optimizer.strategies.base import clone_payload
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.tokenization import HeuristicTokenCounter

from .prism_gemini38_profile import MODEL, POLICY, registry


def request(ratio=30, *, stream=False):
    if ratio not in (20, 30, 40) or type(ratio) is not int or type(stream) is not bool:
        raise ValueError('SYNTHETIC_CASE_INVALID')
    original, _ = f.fixture('SMALL_40', '0123456789abcdef0123456789abcdef')
    originals = f.distinct(original)['retrieved_documents']
    # 35 equal-sized units: approximately 20/30/40% duplicate context; common
    # instructions/schema reduce the duplicate fraction of the entire input.
    duplicates = 35 * ratio // 100
    documents = []
    for i, doc in enumerate(originals[:35-duplicates]):
        doc = clone_payload(doc)
        doc['content'] += ' Delivery date 2026-09-27. Label नमस्ते🌍. Never change either.'
        documents.append(doc)
        if i < duplicates:
            documents.append(clone_payload(doc))
    original['retrieved_documents'] = documents
    original['model'] = MODEL
    original['stream'] = stream
    return original


def native(original):
    value = f.native(f.render(original))
    # 3.8 Flash does not support minimal thinking. All routes use identical low.
    value['generationConfig']['thinkingConfig'] = {'thinkingLevel': 'low'}
    return value


def context(original, original_tokens, after_tokens):
    item = registry().get('GEMINI', MODEL)
    pricing = ProviderPricing(provider='GEMINI', model=MODEL, input_cost_per_million=.75,
                             cached_input_cost_per_million=.075, output_cost_per_million=3.75)
    features = analyze_request(original, capabilities=item.capabilities, policy=POLICY,
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True,
                                estimated_output_tokens=512))
    # Exact native counts are trusted observer inputs. Local TEST DATA tests
    # must label their receipts; the runtime never uses estimates for this gate.
    features = replace(features, original_input_tokens=original_tokens,
        stable_prefix_tokens=0, dynamic_tokens=original_tokens,
        duplicate_token_estimate=min(features.duplicate_token_estimate, original_tokens),
        low_relevance_token_estimate=min(features.low_relevance_token_estimate, original_tokens),
        tool_schema_tokens=min(features.tool_schema_tokens, original_tokens), cache_eligible=False)
    estimate = estimate_strategy(features, pricing, item.capabilities, POLICY,
        StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after_tokens,
            output_tokens=512, infrastructure_cost_usd=.0020033, added_latency_ms=100,
            latency_cost_per_ms_usd=.000001, quality_failure_probability=0, quality_confidence=1))
    decision = plan_request(features, pricing, item.capabilities, POLICY, (estimate,))
    documents = original['retrieved_documents']
    removable = frozenset(i for i, doc in enumerate(documents) if doc in documents[:i])
    return ExecutionContext(decision=decision, features=features, pricing=pricing,
        capabilities=item.capabilities, policy=POLICY, destination_route_allowed=True,
        chunk_permissions=ChunkPermissions(deduplicate_indices=removable))


def integrity(original, ctx):
    optimized = f.distinct(original)
    evaluation = f.integrity(original, optimized, ctx)
    # Stronger checks include each unique source and every full protected unit.
    assert optimized['messages'] == original['messages']
    assert optimized['tools'] == original['tools']
    assert optimized['response_format'] == original['response_format']
    return optimized, evaluation


def estimated_tokens(original):
    # Output is explicitly heuristic; it cannot create a live COUNT receipt.
    return HeuristicTokenCounter().count(json.dumps(native(original), ensure_ascii=False)).estimated_token_count
