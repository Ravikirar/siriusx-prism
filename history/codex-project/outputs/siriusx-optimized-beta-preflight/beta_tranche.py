"""Offline-only controls for a proposed, separately authorized private beta.

This module has no provider client, key handling, dispatch, or ledger writes.
The live shared ledger and frozen Beta.2 gates remain authoritative.
"""

from collections import deque
from decimal import Decimal
from hashlib import sha256
from statistics import median

MAX_PAIRS = 25
MAX_GENERATIONS = 2 * MAX_PAIRS
TRANCHE_SUBCAP_USD = Decimal('0.22')
PER_GENERATION_RESERVATION_USD = Decimal('0.004395')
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
        self.recent = deque(maxlen=10)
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


def direct_disposition(status, breaker):
    """One DIRECT outcome; never sends a raw or optimized substitute."""
    if breaker.open:
        return 'STOP_TRANCHE'
    opened = breaker.record(status)
    if provider_unavailable(status):
        return 'STOP_TRANCHE' if opened else 'NEXT_INDEPENDENT_PAIR'
    return 'OPTIMIZED_PRECHECK' if status == 200 else 'STOP_TRANCHE'


def optimized_disposition(qualification, breaker):
    """Fail closed at the last local gate; no fallback dispatch to pass a test."""
    if breaker.open:
        return 'STOP_TRANCHE'
    if (type(qualification) is not dict or qualification.get('eligible') is not True or
            qualification.get('provider_measured') is not True or
            qualification.get('cache_state') != 'CACHE_INELIGIBLE' or
            qualification.get('quality') != 'PASS' or
            qualification.get('strategy') != 'DEDUPLICATE' or
            qualification.get('accepted') is not True or
            qualification.get('actual_tokens_removed', 0) < 2000):
        return 'STOP_TRANCHE'
    return 'SIRIUSX_DEDUPLICATE_ONLY'


def reserve_admissible(*, tranche_reserved, lifetime_reserved, daily_reserved,
                       hourly_reserved, request_reserved, amount=PER_GENERATION_RESERVATION_USD):
    """Dry-run overlay; real dispatch must separately call the shared ledger."""
    values = tuple(Decimal(str(value)) for value in (tranche_reserved, lifetime_reserved,
                                                    daily_reserved, hourly_reserved,
                                                    request_reserved, amount))
    if any(not value.is_finite() or value < 0 for value in values):
        return False
    tranche, lifetime, daily, hourly, request, amount = values
    return (amount <= PER_GENERATION_RESERVATION_USD and
            tranche + amount <= TRANCHE_SUBCAP_USD and
            lifetime + amount <= Decimal('1.00') and
            daily + amount <= Decimal('0.25') and
            hourly + amount <= Decimal('0.10') and
            request + amount <= Decimal('0.02'))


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


def offline_candidate(index, cohort, protocol):
    ratio, style, original = candidate(index, cohort)
    transformed, integrity = cohort.transform(original)
    before, after = cohort.native(original), cohort.native(transformed)
    docs = original['retrieved_documents']
    duplicate_units = len(docs) - len(transformed['retrieved_documents'])
    return {
        'id': f'SYN-{index:02d}', 'model': 'gemini-3.8-flash',
        'constructed_duplicate_percent': str(Decimal(duplicate_units) * 100 / len(docs)),
        'exact_duplicate_units': duplicate_units, 'total_context_units': len(docs),
        'style': style, 'original_body_sha256': sha256(protocol.encode(before)).hexdigest(),
        'transformed_body_sha256': sha256(protocol.encode(after)).hexdigest(),
        'offline_integrity': integrity['quality'], 'native_count_status': 'PENDING',
        'cache_state': 'UNKNOWN', 'live_eligible': False,
    }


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


def completed_pair(row):
    """Only fully matched live records enter saving or latency statistics."""
    if type(row) is not dict or row.get('completed') is not True:
        return None
    before_receipt, after_receipt = row.get('before_receipt'), row.get('after_receipt')
    if (type(before_receipt) is not dict or type(after_receipt) is not dict or
            before_receipt.get('source') != 'LIVE_GEMINI_COUNT_TOKENS' or
            after_receipt.get('source') != 'LIVE_GEMINI_COUNT_TOKENS' or
            before_receipt.get('model') != 'gemini-3.8-flash' or
            after_receipt.get('model') != 'gemini-3.8-flash'):
        return None
    direct, optimized, quote = row.get('direct'), row.get('optimized'), row.get('economics')
    if (not all(type(item) is dict for item in (direct, optimized, quote)) or
            direct.get('http_status') != 200 or optimized.get('http_status') != 200 or
            direct.get('quality') != optimized.get('quality') or direct.get('quality') != 'PASS' or
            optimized.get('integrity_quality') != 'PASS' or
            optimized.get('cache_state') != 'CACHE_INELIGIBLE' or
            optimized.get('fallback_action') != 'NONE' or
            optimized.get('strategy') != 'DEDUPLICATE' or
            not quote.get('accepted')):
        return None
    before = direct['usage']['promptTokenCount']
    after = optimized['usage']['promptTokenCount']
    if (type(before) is not int or type(after) is not int or
            before != optimized.get('original_provider_tokens') or
            after != optimized.get('transformed_provider_tokens') or
            before != before_receipt.get('tokens') or
            after != after_receipt.get('tokens') or
            before - after != optimized.get('actual_tokens_removed') or
            before - after < 2000 or before > 3300 or before >= 4096 or
            Decimal(str(optimized['optimization_ms'])) > 500 or
            before != quote.get('original_tokens') or after != quote.get('forwarded_tokens')):
        return None
    decimal = lambda key: Decimal(str(quote[key]))
    gross = decimal('provider_gross_saving_usd')
    net = decimal('modelled_net_usd')
    direct_input = decimal('baseline_input_usd')
    optimized_input = decimal('optimized_input_usd')
    if (gross != direct_input - optimized_input or gross <= 0 or net <= 0):
        return None
    direct_output = decimal('output_cost_direct_usd')
    optimized_output = decimal('output_cost_optimized_usd')
    return {
        'pair': row['pair'], 'direct_input_tokens': before, 'optimized_input_tokens': after,
        'removed_tokens': before-after,
        'reduction_percent': str(Decimal(before-after) * 100 / before),
        'direct_provider_cost_usd': str(direct_input + direct_output),
        'optimized_provider_cost_usd': str(optimized_input + optimized_output),
        'provider_input_gross_saving_usd': str(gross),
        'provider_total_cost_difference_usd': str(direct_input + direct_output - optimized_input - optimized_output),
        'siriusx_execution_cost_usd': str(decimal('execution_usd')),
        'modelled_net_saving_usd': str(net),
        'policy_baseline_usd': str(decimal('baseline_total_usd')),
        'baseline_input_usd': str(direct_input),
        'optimization_latency_ms': float(optimized['optimization_ms']),
        'ttft_delta_ms': optimized['ttft_ms'] + optimized['optimization_ms'] - direct['ttft_ms'],
        'total_latency_delta_ms': optimized['latency_ms'] + optimized['optimization_ms'] - direct['latency_ms'],
        'quality': 'PASS', 'integrity': 'PASS',
    }


def _p95(values):
    if len(values) == 1:
        return values[0]
    ordered = sorted(values)
    position = (len(ordered) - 1) * .95
    low = int(position)
    return ordered[low] + (ordered[min(low+1, len(ordered)-1)] - ordered[low]) * (position-low)


def aggregate(rows, *, provider_attempts, provider_failures, quality_evaluations=0,
              quality_failures=0):
    if (any(type(x) is not int or x < 0 for x in
            (provider_attempts, provider_failures, quality_evaluations, quality_failures)) or
            provider_failures > provider_attempts or quality_failures > quality_evaluations):
        raise ValueError('AGGREGATE_COUNTS_INVALID')
    pairs = [value for row in rows if (value := completed_pair(row)) is not None]
    if len({pair['pair'] for pair in pairs}) != len(pairs):
        raise ValueError('DUPLICATE_MATCHED_PAIR')
    gross = sum((Decimal(x['provider_input_gross_saving_usd']) for x in pairs), Decimal(0))
    net = sum((Decimal(x['modelled_net_saving_usd']) for x in pairs), Decimal(0))
    baseline_input = sum((Decimal(x['baseline_input_usd']) for x in pairs), Decimal(0))
    baseline_policy = sum((Decimal(x['policy_baseline_usd']) for x in pairs), Decimal(0))
    latency = [x['optimization_latency_ms'] for x in pairs]
    reductions = [float(x['reduction_percent']) for x in pairs]
    return {
        'completed_pairs': len(pairs), 'completed_pair_metrics': pairs,
        'provider_input_gross_saving_usd': str(gross),
        'aggregate_gross_saving_percent': str(gross / baseline_input * 100) if baseline_input else None,
        'modelled_net_saving_usd': str(net),
        'aggregate_modelled_net_percent': str(net / baseline_policy * 100) if baseline_policy else None,
        'median_reduction_percent': median(reductions) if reductions else None,
        'median_tokens_removed': median([x['removed_tokens'] for x in pairs]) if pairs else None,
        'median_optimization_latency_ms': median(latency) if latency else None,
        'p95_optimization_latency_ms': _p95(latency) if latency else None,
        'quality_failure_rate_percent': str(Decimal(quality_failures) / quality_evaluations * 100)
            if quality_evaluations else None,
        'provider_failure_rate_percent': str(Decimal(provider_failures) / provider_attempts * 100)
            if provider_attempts else None,
        'provider_failure_denominator': provider_attempts,
        'quality_failure_denominator': quality_evaluations,
    }
