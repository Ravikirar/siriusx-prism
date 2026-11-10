"""Separate beta profile; no mutation of frozen or operational configuration."""
from dataclasses import replace
from hashlib import sha256

from siriusx_beta2.cache_applicability import (
    CacheApplicability,
    CacheReason,
    CacheState,
    EvidenceSource,
)
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.economics import quote_uncached
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import GatewayProviders, ProviderRoute
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.provider_registry import ProviderRegistry

MODEL = 'gemini-3.8-flash'
SERVICE = 'GEMINI_DEVELOPER_GENERATE_CONTENT'
CACHE_MINIMUM = 4096
DOCUMENTATION_URL = 'https://ai.google.dev/gemini-api/docs/generate-content/caching'
RETRIEVED_DATE = '2026-09-27'
BASE = 'https://generativelanguage.googleapis.com/v1beta/models/' + MODEL
# Explicit profile-only paid standard text snapshot, not an invoice or RC1 default.
PRICING_URL = 'https://ai.google.dev/gemini-api/docs/pricing'
LIMITS = replace(BetaConfig(), input_usd_per_million='0.75',
                 cached_input_usd_per_million='0.075', output_usd_per_million='3.75')
# LIMITS carries legacy model identity; use it ONLY for the retained limits/cost
# formulas. All routing, capabilities and model identity use this new registry.
POLICY = replace(default_policy(),
    minimum_net_saving_usd=float(LIMITS.minimum_modelled_net_saving_usd),
    minimum_net_saving_percent=float(LIMITS.minimum_modelled_net_saving_percent),
    max_added_latency_ms=LIMITS.maximum_added_latency_ms,
    allow_context_pruning=False, allow_semantic_compression=False,
    allow_model_routing=False, allow_native_compaction=False)


def registry():
    value = ProviderRegistry()
    value.register(ProviderPricing(provider='GEMINI', model=MODEL,
        input_cost_per_million=.75, cached_input_cost_per_million=.075,
        output_cost_per_million=3.75),
        ProviderCapabilities(provider='GEMINI', model=MODEL, context_window=1048576,
            supports_tools=True, supports_streaming=True, supports_prompt_cache=True,
            cache_minimum_tokens=CACHE_MINIMUM, cache_requires_exact_prefix=True,
            supports_native_compaction=False, supports_vision=False))
    return value


def pipeline(*, privacy=PrivacyStatus.ALLOWED, route_allowed=True):
    route = ProviderRoute(provider='GEMINI', model=MODEL, endpoint=BASE+':generateContent')
    security = SecurityPolicy(privacy_status=privacy,
        allowed_routes=frozenset({('GEMINI', MODEL)}) if route_allowed else frozenset())
    return GatewayPipeline(GatewayProviders(registry(), (route,)), security, POLICY)


def cache_mechanism(native):
    """Closed native requests: reject explicit/stateful references anywhere."""
    blocked = {'cachedcontent', 'cached_content', 'previous_interaction_id',
               'previousinteractionid', 'session', 'session_id', 'thoughtsignature'}
    stack = [native]
    nodes = 0
    while stack:
        nodes += 1
        if nodes > 10000:
            return True
        item = stack.pop()
        if isinstance(item, dict):
            if any(type(k) is not str or k.casefold() in blocked for k in item):
                return True
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def classify(native, receipt, *, model=MODEL):
    """Receipt is created by the trusted observer, never a client override.

    Its digest is permitted only for this closed, public synthetic cohort.
    TEST DATA receipts exercise policy offline; they do not calibrate a model.
    """
    from .native_protocol import encode
    source = (EvidenceSource.LOCAL_MOCK_IMPLEMENTATION if type(receipt) is dict
              and receipt.get('source') == 'TEST_DATA' else EvidenceSource.OFFICIAL_PROVIDER_DOCUMENTATION)
    unknown = CacheApplicability(CacheState.UNKNOWN, CacheReason.CACHE_STATUS_UNKNOWN, source, 0)
    if (model != MODEL or type(native) is not dict or cache_mechanism(native) or
            type(receipt) is not dict or set(receipt) != {'model', 'tokens', 'body_sha256', 'source'} or
            receipt['model'] != MODEL or receipt['source'] not in {'LIVE_GEMINI_COUNT_TOKENS', 'TEST_DATA'} or
            type(receipt['tokens']) is not int or not 0 < receipt['tokens'] < CACHE_MINIMUM):
        return unknown
    try:
        digest = sha256(encode(native)).hexdigest()
    except (ValueError, TypeError, UnicodeError):
        return unknown
    if receipt['body_sha256'] != digest:
        return unknown
    return CacheApplicability(CacheState.CACHE_INELIGIBLE, CacheReason.BELOW_CACHE_MINIMUM,
        EvidenceSource.LOCAL_MOCK_IMPLEMENTATION if receipt['source'] == 'TEST_DATA'
        else EvidenceSource.OFFICIAL_PROVIDER_DOCUMENTATION, 1)


def reason(applicability):
    return ('BELOW_DOCUMENTED_CACHE_MINIMUM' if applicability.cache_state is CacheState.CACHE_INELIGIBLE
            else applicability.cache_reason_code.value)


def preflight(native, receipt, forwarded_tokens, added_ms, *, quality='PASS',
              privacy=True, route_allowed=True, capacity_ready=True):
    applicability = classify(native, receipt)
    if not privacy or not route_allowed:
        return {'strategy': Strategy.STOP.value, 'eligible': False, 'reason': 'PRIVACY_OR_ROUTE_BLOCKED'}
    if (not capacity_ready or applicability.cache_state is not CacheState.CACHE_INELIGIBLE):
        return {'strategy': Strategy.NO_OP.value, 'eligible': False, 'reason': 'CACHE_OR_CAPACITY_UNVERIFIED'}
    q = quote_uncached(LIMITS, receipt['tokens'], forwarded_tokens, added_ms, applicability, quality=quality)
    return {'strategy': Strategy.DEDUPLICATE.value if q.accepted else Strategy.NO_OP.value,
            'eligible': q.accepted, 'reason': q.reason, **q.metadata()}
