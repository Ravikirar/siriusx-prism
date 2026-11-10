"""Marginal economics correction, outside frozen RC1 and retained beta builds."""
import math
from dataclasses import replace
from decimal import ROUND_CEILING, Decimal

from siriusx_beta2.cache_applicability import (
    CacheApplicability,
    CacheReason,
    CacheState,
    EvidenceSource,
)
from siriusx_beta2.errors import Code

from . import prism_gemini38_profile as profile

LIMITS = replace(profile.LIMITS, count_reservation_usd='0')
MAXIMUM_COHORT_TOKENS = 3300


def classify(native, receipt):
    applicability = profile.classify(native, receipt)
    if (applicability.cache_state is CacheState.CACHE_INELIGIBLE
            and receipt['tokens'] <= MAXIMUM_COHORT_TOKENS):
        return applicability
    return CacheApplicability(CacheState.UNKNOWN, CacheReason.CACHE_STATUS_UNKNOWN,
                             EvidenceSource.UNVERIFIED, 0)


def quote(original_tokens, forwarded_tokens, added_ms, applicability, *, quality='PASS', config=LIMITS):
    if (not isinstance(applicability, CacheApplicability) or type(original_tokens) is not int
            or type(forwarded_tokens) is not int
            or not 0 < forwarded_tokens <= original_tokens <= config.maximum_request_tokens
            or type(added_ms) not in (int, float) or not math.isfinite(added_ms) or not 0 <= added_ms <= 60000):
        raise ValueError('BETA_ECONOMICS_INVALID')
    before, after = Decimal(original_tokens), Decimal(forwarded_tokens)
    removed = before - after
    rate = config.money('input_usd_per_million') / 1000000
    baseline_input, optimized_input = before * rate, after * rate
    # Identical configured output bounds on BOTH counterfactual paths. This
    # credits no output reduction and does not assert equal realized outputs.
    output = config.maximum_output_tokens * config.money('output_usd_per_million') / 1000000
    baseline_total, optimized_provider = baseline_input + output, optimized_input + output
    seconds = Decimal(str(added_ms)) / 1000
    billed = max(Decimal('.1'), (seconds / Decimal('.1')).to_integral_value(rounding=ROUND_CEILING) * Decimal('.1'))
    execution = billed * config.money('execution_usd_per_second') + config.money('execution_request_fee_usd')
    penalty = seconds * config.money('latency_penalty_usd_per_second')
    count_cost = 2 * config.money('count_reservation_usd')
    other = Decimal(0)  # No additional fixed service/grounding/storage is enabled.
    gross = baseline_total - optimized_provider
    net = gross - execution - penalty - count_cost - other
    percent = net / baseline_total * 100
    # Same percentage basis as core planner: complete target/provider cost.
    monetary = (gross > 0 and gross >= config.money('minimum_provider_gross_saving_usd')
                and gross / baseline_total * 100 >= config.money('minimum_provider_gross_saving_percent')
                and net > 0 and net >= config.money('minimum_modelled_net_saving_usd')
                and percent >= config.money('minimum_modelled_net_saving_percent'))
    reason = (Code.QUALITY if quality != 'PASS' else
              Code.LATENCY if added_ms > config.maximum_added_latency_ms else
              Code.TOO_SMALL if removed < config.minimum_duplicate_tokens or
                  removed / before < config.money('minimum_duplicate_ratio') else
              Code.CACHE if applicability.cache_state is not CacheState.CACHE_INELIGIBLE else
              Code.SAVING if not monetary else Code.ACCEPTED)
    terms = {'baseline_input_usd': baseline_input, 'optimized_input_usd': optimized_input,
        'baseline_output_reservation_usd': output, 'optimized_output_reservation_usd': output,
        'incremental_output_reservation_usd': Decimal(0), 'count_tokens_reservation_usd': count_cost,
        'execution_usd': execution, 'latency_penalty_usd': penalty, 'other_fixed_reservation_usd': other,
        'baseline_total_usd': baseline_total, 'optimized_total_usd': optimized_provider + execution + penalty + count_cost + other,
        'provider_gross_saving_usd': gross, 'modelled_net_usd': net, 'modelled_net_percent': percent}
    return dict(accepted=reason is Code.ACCEPTED, reason=reason.value,
        monetary_thresholds_passed=monetary, original_tokens=original_tokens,
        forwarded_tokens=forwarded_tokens, removed_tokens=int(removed),
        **{k: str(v) for k, v in terms.items()})


def preflight(native, receipt, forwarded_tokens, added_ms, *, quality='PASS',
              privacy=True, route_allowed=True, capacity_ready=True):
    applicability = classify(native, receipt)
    if not privacy or not route_allowed:
        return {'strategy': 'STOP', 'eligible': False, 'reason': 'PRIVACY_OR_ROUTE_BLOCKED'}
    if not capacity_ready or applicability.cache_state is not CacheState.CACHE_INELIGIBLE:
        return {'strategy': 'NO_OP', 'eligible': False, 'reason': 'CACHE_OR_CAPACITY_UNVERIFIED'}
    result = quote(receipt['tokens'], forwarded_tokens, added_ms, applicability, quality=quality)
    return dict(strategy='DEDUPLICATE' if result['accepted'] else 'NO_OP',
                eligible=result['accepted'], **result)
