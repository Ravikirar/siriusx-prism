"""Public RAG fixtures, produced only in memory. No arbitrary customer input."""
from decimal import ROUND_HALF_UP, Decimal

from siriusx_beta2 import fixtures as f
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.contracts import ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.strategies import ChunkPermissions, ExecutionContext
from siriusx_optimizer.strategies.base import clone_payload
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.structure import inspect_structure
from siriusx_optimizer.tokenization import HeuristicTokenCounter

from . import cohort
from . import prism_gemini38_profile as profile

RATIOS = (65, 70, 75)
UNITS = 27


def request(nominal_ratio, *, density=None, units=UNITS):
    if type(nominal_ratio) is not int or nominal_ratio not in RATIOS:
        raise ValueError('SYNTHETIC_CASE_INVALID')
    density = nominal_ratio if density is None else density
    if type(density) is not int or not nominal_ratio <= density <= 85:
        raise ValueError('SYNTHETIC_DENSITY_INVALID')
    if type(units) is not int or not 24 <= units <= 29:
        raise ValueError('SYNTHETIC_SIZE_INVALID')
    # Keep existing instructions, tool exchange, schema and native adapter.
    original = cohort.request(20)
    sources = f.distinct(original)['retrieved_documents']
    copies = int((Decimal(units) * density / 100).to_integral_value(rounding=ROUND_HALF_UP))
    unique = units - copies
    documents = []
    for i, source in enumerate(sources[:unique]):
        doc = clone_payload(source)
        doc['content'] = doc['content'].replace(
            'Copies are idempotent; facts do not accumulate by repetition.',
            'Inspection holds apply to this inventory. Never combine stock from other bays.').replace(
            'Non-semantic trial marker 01234567.',
            f'Bay B{i:02d} capacity is {120+i} kilograms.')
        # Unique bay/capacity/source facts are retained by exact dedupe.
        documents.append(doc)
    layout = []
    for i in range(units):
        layout.append(clone_payload(documents[i % unique]))
    original['retrieved_documents'] = layout
    original['stream'] = False
    return original


def context(original):
    projected = f.distinct(original)
    caps = profile.registry().get('GEMINI', profile.MODEL).capabilities
    prices = ProviderPricing(provider='GEMINI', model=profile.MODEL, input_cost_per_million=.75,
                            cached_input_cost_per_million=.075, output_cost_per_million=3.75)
    # Retain the analyzer's original structure estimates to satisfy the frozen
    # execution binding. Native counts belong to separate qualification receipts.
    features = analyze_request(original, capabilities=caps, policy=profile.POLICY,
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True,
                                estimated_output_tokens=512))
    after = inspect_structure(projected, HeuristicTokenCounter()).input_tokens
    estimate = estimate_strategy(features, prices, caps, profile.POLICY,
        StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after, output_tokens=512,
            infrastructure_cost_usd=.0000033, added_latency_ms=100,
            latency_cost_per_ms_usd=.000001, quality_failure_probability=0, quality_confidence=1))
    decision = plan_request(features, prices, caps, profile.POLICY, (estimate,))
    docs = original['retrieved_documents']
    return ExecutionContext(decision=decision, features=features, pricing=prices, capabilities=caps,
        policy=profile.POLICY, destination_route_allowed=True,
        chunk_permissions=ChunkPermissions(deduplicate_indices=frozenset(i for i, doc in enumerate(docs) if doc in docs[:i])))


def transform(original):
    ctx = context(original)
    # Estimates permit ONLY this offline deterministic transform. Qualification
    # is separately controlled by live count receipts and unchanged beta floors.
    transformed, diagnostics = f.transform(original, ctx)
    return transformed, diagnostics


def native(original):
    return cohort.native(original)
