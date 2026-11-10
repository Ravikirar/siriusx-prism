"""Closed offline fixture domain. Nothing here is an installed/live gateway.

Only fictional, generated data is admitted. No customer request, callback,
module path, tokenizer, evaluator or executable configuration is accepted.
"""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from time import perf_counter
import math

from siriusx_beta2 import fixtures as f
from siriusx_beta2.config import BetaConfig
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.strategies.base import clone_payload

COHORTS = {'MEDIUM': 320, 'LARGE': 800, 'VERY_LARGE': 1200, 'MAXIMUM': 1228}
LAYOUTS = ('INTERLEAVED', 'TAIL', 'REVERSED', 'REPETITIVE', 'UNICODE')
MAX_UNITS = 1228
MAX_NATIVE_BYTES = 325000  # TEST DATA counter: 65000 tokens, unchanged policy cap.


@dataclass(frozen=True, slots=True)
class Job:
    cohort: str
    layout: str = 'INTERLEAVED'
    nonce: str = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'

    def __post_init__(self):
        if (type(self.cohort) is not str or self.cohort not in COHORTS or
                type(self.layout) is not str or self.layout not in LAYOUTS or
                type(self.nonce) is not str or len(self.nonce) != 32 or
                any(c not in '0123456789abcdef' for c in self.nonce)):
            raise ValueError('OFFLINE_JOB_INVALID')


def require_job(job):
    if type(job) is not Job:
        raise ValueError('OFFLINE_JOB_INVALID')
    job.__post_init__()


def fixture(job):
    require_job(job)
    original, _ = f.fixture('MEDIUM_40', job.nonce)
    count = COHORTS[job.cohort]
    duplicates = count * 40 // 100
    unique = count - duplicates if job.layout != 'REPETITIVE' else 1
    template = original['retrieved_documents'][0]
    documents = []
    for i in range(unique):
        document = {key: value.replace('U000000', f'U{i:06d}') for key, value in template.items()}
        if job.layout == 'UNICODE':
            document['content'] += 'Ω'
        documents.append(document)
    if job.layout == 'REPETITIVE':
        documents *= count
    elif job.layout in ('TAIL', 'REVERSED'):
        documents += documents[:duplicates]
        if job.layout == 'REVERSED':
            documents.reverse()
    else:
        documents = [value for i, value in enumerate(documents)
                     for value in ([value, clone_payload(value)] if i < duplicates else [value])]
    original['retrieved_documents'] = documents
    # Fixture generation is closed; keys/content length and node count have
    # compile-time maxima (1228 units, <512 characters/unit, depth <16).
    assert len(documents) <= MAX_UNITS
    assert all(len(d['content']) < 512 for d in documents)
    seen, removable = set(), set()
    for i, doc in enumerate(documents):
        key = f.p.encode(doc)
        if key in seen:
            removable.add(i)
        seen.add(key)
    if job.cohort == 'MAXIMUM':
        # Reach the exact unchanged 65000-token MOCK boundary using bounded
        # inert whitespace, not a reinterpretation of native Gemini accounting.
        used = len(f.p.encode(f.native(f.render(original))))
        padding = MAX_NATIVE_BYTES - used
        if not 0 <= padding <= MAX_NATIVE_BYTES:
            raise ValueError('OFFLINE_INPUT_LIMIT')
        original['messages'][0]['content'] += ' ' * padding
    return original, frozenset(removable)


def contract():
    config = BetaConfig()
    pricing = ProviderPricing(provider='GEMINI', model=config.model, input_cost_per_million=.25,
        cached_input_cost_per_million=.025, output_cost_per_million=1.5)
    # These are the old worker's structural settings, NOT cache classification
    # evidence. The parent keeps Gemini UNKNOWN and never invokes a live route.
    caps = ProviderCapabilities(provider='GEMINI', model=config.model, context_window=1048576,
        supports_tools=True, supports_streaming=True, supports_prompt_cache=True,
        supports_native_compaction=False, supports_vision=False, cache_minimum_tokens=1048576,
        cache_requires_exact_prefix=True)
    return config, pricing, caps


class Timings:
    """One clock pair per coarse call, never recursive/per-token instrumentation."""
    def __init__(self):
        self.values = {}

    @contextmanager
    def span(self, name):
        start = perf_counter()
        try:
            yield
        finally:
            self.values[name] = self.values.get(name, 0) + (perf_counter() - start) * 1000


def stats(values):
    ordered = sorted(values)
    return {name: ordered[max(0, math.ceil(len(ordered) * p) - 1)]
            for name, p in (('median', .5), ('p90', .9), ('p95', .95), ('p99', .99))}


def linear_context(original, removable, pricing, caps, rate):
    """Identical frozen planning/checks; supplied exact fixture permissions.

    Removes only the old quadratic permission enumeration. Permission source
    remains the closed fictional fixture, never client assertions.
    """
    counter, rules = f.HeuristicTokenCounter(), f.policy()
    features = f.analyze_request(original, capabilities=caps, policy=rules,
        context=f.AnalysisContext(privacy_status=f.PrivacyStatus.ALLOWED,
            original_route_allowed=True, estimated_output_tokens=512))
    metadata = f.inspect_structure(f.distinct(original), counter)
    estimate = f.estimate_strategy(features, pricing, caps, rules, f.StrategyProjection(
        strategy=f.Strategy.DEDUPLICATE, input_tokens=metadata.input_tokens, output_tokens=512,
        cacheable_input_tokens=0, cache_hit_probability=0,
        infrastructure_cost_usd=float(rate) * .1, added_latency_ms=100,
        latency_cost_per_ms_usd=0, quality_failure_probability=0, quality_confidence=1))
    decision = f.plan_request(features, pricing, caps, rules, (estimate,))
    rules = replace(rules, max_added_latency_ms=500)
    return f.ExecutionContext(decision=decision, features=features, pricing=pricing,
        capabilities=caps, policy=rules, destination_route_allowed=True,
        chunk_permissions=f.ChunkPermissions(deduplicate_indices=removable))
