"""Qualified Stage 7 definitions; staging-only runners omitted."""
from collections import deque

MAX_PAIRS = 25
PROVIDER_ERROR_STATUSES = frozenset({429, *range(500, 600)})


def provider_unavailable(status):
    return type(status) is int and status in PROVIDER_ERROR_STATUSES


class ProviderCircuitBreaker:
    """Open after 3 consecutive errors or 4/10 recent provider operations.

    Count and generation operations are observations; a successful provider
    response resets the consecutive counter. An open breaker never recloses
    during this tranche. No retry is encoded here.
    """

    def __init__(self):
        self.recent: deque[bool] = deque(maxlen=10)
        self.consecutive = 0
        self.open = False

    def record(self, status):
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError('PROVIDER_STATUS_INVALID')
        if self.open:
            return True
        failed = provider_unavailable(status)
        self.recent.append(failed)
        self.consecutive = self.consecutive + 1 if failed else 0
        self.open = (self.consecutive >= 3 or
                     (len(self.recent) == 10 and sum(self.recent) >= 4))
        return self.open


def candidate(index, cohort):
    """Create one distinct, public synthetic payload only in request memory."""
    if type(index) is not int or not 1 <= index <= MAX_PAIRS:
        raise ValueError('CANDIDATE_INDEX_INVALID')
    ratio = (65, 70, 75)[(index - 1) % 3]
    original = cohort.request(ratio, density=ratio, units=28)
    # Same constraints/schema/tool protocol; small case-specific evidence label.
    # Every changed native body requires its own provider count receipts.
    style = ('plain', 'unicode_hindi', 'numerical', 'negation', 'structured_tool')[(index - 1) % 5]
    suffixes = {
        'plain': ' This is fictional inventory trial {id}.',
        'unicode_hindi': ' परीक्षण {id}: नमस्ते; preserve the required JSON.',
        'numerical': ' Trial {id}: keep quantity 50 and version 2.1.',
        'negation': ' Trial {id}: never include excluded red boxes.',
        'structured_tool': ' Trial {id}: preserve the tool evidence and JSON schema.',
    }
    original['messages'][-1]['content'] += suffixes[style].format(id=f'{index:02d}')
    return ratio, style, original


def qualify_exact(original_native, transformed_native, before, after, count_only,
                  *, quality='PASS', privacy=True, route_allowed=True,
                  capacity_ready=True, added_ms=100):
    if before is None or after is None:
        return {'eligible': False, 'reason': 'EXACT_NATIVE_COUNTS_REQUIRED',
                'cache_state': 'UNKNOWN'}
    if before.get('source') != 'LIVE_GEMINI_COUNT_TOKENS' or after.get('source') != 'LIVE_GEMINI_COUNT_TOKENS':
        return {'eligible': False, 'reason': 'LIVE_NATIVE_COUNTS_REQUIRED',
                'cache_state': 'UNKNOWN'}
    return count_only.qualify(original_native, transformed_native, before, after,
                              quality=quality, privacy=privacy,
                              route_allowed=route_allowed,
                              capacity_ready=capacity_ready, added_ms=added_ms)
