"""Qualified Stage 7 definitions; staging-only runners omitted."""
from decimal import Decimal
from hashlib import sha256

from . import economics_correction as economics
from . import native_protocol as p
from . import prism_gemini38_profile as profile


def record_receipt(native, count, source):
    return {'model': profile.MODEL, 'tokens': p.integer(count, zero=False),
        'body_sha256': sha256(p.encode(native)).hexdigest(), 'source': source}


def qualify(original, transformed, before, after, *, added_ms=100, quality='PASS',
            privacy=True, route_allowed=True, capacity_ready=True):
    # Both provider receipts must bind to their exact body/model/source. Do not
    # promote heuristic counts or mix a live original with a mock transformed.
    expected = {'model', 'tokens', 'body_sha256', 'source'}
    valid = all(type(item) is dict and set(item) == expected for item in (before, after))
    valid = valid and before['source'] == after['source'] and before['source'] in ('TEST_DATA', 'LIVE_GEMINI_COUNT_TOKENS')
    valid = valid and all(item['model'] == profile.MODEL and type(item['tokens']) is int
        and item['tokens'] > 0 and item['body_sha256'] == sha256(p.encode(body)).hexdigest()
        for body, item in ((original, before), (transformed, after)))
    if not privacy or not route_allowed:
        return {'strategy': 'STOP', 'eligible': False, 'reason': 'PRIVACY_OR_ROUTE_BLOCKED'}
    if not valid or after['tokens'] > before['tokens']:
        return {'strategy': 'NO_OP', 'eligible': False, 'reason': 'NATIVE_COUNT_EVIDENCE_UNVERIFIED', 'cache_state': 'UNKNOWN'}
    applicability = economics.classify(original, before)
    if profile.cache_mechanism(transformed):
        return {'strategy': 'NO_OP', 'eligible': False, 'reason': 'CACHE_REFERENCE_PRESENT', 'cache_state': 'UNKNOWN'}
    result = economics.preflight(original, before, after['tokens'], added_ms,
        quality=quality, privacy=privacy, route_allowed=route_allowed, capacity_ready=capacity_ready)
    # A TEST DATA result is never authorization for a live optimized call.
    return dict(original_provider_tokens=before['tokens'], transformed_provider_tokens=after['tokens'],
        actual_tokens_removed=before['tokens']-after['tokens'],
        actual_reduction_percent=str((Decimal(before['tokens']-after['tokens']) / before['tokens']) * 100),
        cache_state=applicability.cache_state.value, cache_reason=profile.reason(applicability),
        provider_measured=before['source'] == 'LIVE_GEMINI_COUNT_TOKENS', quality=quality, **result)
