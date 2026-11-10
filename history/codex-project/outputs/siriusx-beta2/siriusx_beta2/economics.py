"""Cache-conservative decision accounting. Never infer an uncached baseline."""
import math
from dataclasses import asdict, dataclass
from decimal import ROUND_CEILING, Decimal

from .cache_applicability import CacheApplicability
from .errors import Code


@dataclass(frozen=True)
class Quote:
    accepted: bool
    reason: str
    baseline_lower_usd: str
    baseline_uncached_scenario_usd: str
    optimized_upper_usd: str
    provider_gross_lower_usd: str
    provider_gross_uncached_scenario_usd: str
    execution_usd: str
    diagnostic_count_reservations_usd: str
    latency_penalty_usd: str
    modelled_net_lower_usd: str
    modelled_net_zero_latency_usd: str
    modelled_net_percent: str
    duplicate_ratio: str

    def metadata(self):
        return asdict(self)


def quote(config, original_tokens, forwarded_tokens, added_ms, *, quality='PASS'):
    if (type(original_tokens) is not int or type(forwarded_tokens) is not int
            or not 0 < forwarded_tokens <= original_tokens <= config.maximum_request_tokens
            or type(added_ms) not in (int, float) or not 0 <= added_ms <= 60000):
        raise ValueError('BETA_ECONOMICS_INVALID')
    before, after = Decimal(original_tokens), Decimal(forwarded_tokens)
    removed = before - after
    ratio = removed / before
    output = config.money('output_usd_per_million') * config.maximum_output_tokens / 1000000
    # Unknown cache accounting: original could receive the entire configured
    # cache discount while the transformed request receives none. Explain the
    # lost discount, but do not add it again to the already repriced target.
    # Baseline output is counterfactual. Credit no avoided output dollars;
    # reserve the full output bound on the optimized side instead.
    lower = before * config.money('cached_input_usd_per_million') / 1000000
    uncached = before * config.money('input_usd_per_million') / 1000000 + output
    upper = after * config.money('input_usd_per_million') / 1000000 + output
    seconds = Decimal(str(added_ms)) / 1000
    billed = max(Decimal('0.1'), (seconds / Decimal('0.1')).to_integral_value(rounding=ROUND_CEILING) * Decimal('0.1'))
    execution = billed * config.money('execution_usd_per_second') + config.money('execution_request_fee_usd')
    # Two native token preflights are reserved, never claimed free or omitted.
    counts = 2 * config.money('count_reservation_usd')
    penalty = seconds * config.money('latency_penalty_usd_per_second')
    gross = lower - upper
    zero = gross - execution - counts
    net = zero - penalty
    percent = net / lower * 100
    gross_percent = gross / lower * 100
    reason = (Code.QUALITY if quality != 'PASS' else
              Code.LATENCY if added_ms > config.maximum_added_latency_ms else
              Code.TOO_SMALL if removed < config.minimum_duplicate_tokens or ratio < config.money('minimum_duplicate_ratio') else
              Code.CACHE if gross <= 0 else
              Code.SAVING if gross < config.money('minimum_provider_gross_saving_usd')
              or gross_percent < config.money('minimum_provider_gross_saving_percent')
              or net <= 0 or net < config.money('minimum_modelled_net_saving_usd')
              or percent < config.money('minimum_modelled_net_saving_percent') else Code.ACCEPTED)
    return Quote(reason is Code.ACCEPTED, reason.value, str(lower), str(uncached), str(upper), str(gross),
                 str(uncached - upper), str(execution), str(counts), str(penalty), str(net), str(zero), str(percent), str(ratio))


def quote_uncached(config, original_tokens, forwarded_tokens, added_ms, applicability, *, quality='PASS'):
    """Verified inapplicability only; configured prices, no cache saving credit.

    This is a candidate calculation, not authorization to dispatch. Local mock
    evidence is never evidence for a live provider. All current beta floors,
    output upper bound and both count reservations are retained.
    """
    if (not isinstance(applicability,CacheApplicability) or
        type(original_tokens) is not int or type(forwarded_tokens) is not int or
        not 0 < forwarded_tokens <= original_tokens <= config.maximum_request_tokens or
        type(added_ms) not in (int,float) or not math.isfinite(added_ms) or not 0 <= added_ms <= 60000):
        raise ValueError('BETA_ECONOMICS_INVALID')
    before,after=Decimal(original_tokens),Decimal(forwarded_tokens)
    ratio=(before-after)/before
    lower=before*config.money('input_usd_per_million')/1000000
    output=config.maximum_output_tokens*config.money('output_usd_per_million')/1000000
    upper=after*config.money('input_usd_per_million')/1000000+output
    seconds=Decimal(str(added_ms))/1000
    billed=max(Decimal('.1'),(seconds/Decimal('.1')).to_integral_value(rounding=ROUND_CEILING)*Decimal('.1'))
    execution=billed*config.money('execution_usd_per_second')+config.money('execution_request_fee_usd')
    counts=2*config.money('count_reservation_usd')
    penalty=seconds*config.money('latency_penalty_usd_per_second')
    gross=lower-upper;zero=gross-execution-counts;net=zero-penalty;percent=net/lower*100
    reason=(Code.QUALITY if quality!='PASS' else
            Code.LATENCY if added_ms>config.maximum_added_latency_ms else
            Code.TOO_SMALL if before-after<config.minimum_duplicate_tokens or ratio<config.money('minimum_duplicate_ratio') else
            Code.CACHE if not applicability.missing_accounting_bypass_allowed else
            Code.SAVING if gross<config.money('minimum_provider_gross_saving_usd') or
                gross/lower*100<config.money('minimum_provider_gross_saving_percent') or net<=0 or
                net<config.money('minimum_modelled_net_saving_usd') or percent<config.money('minimum_modelled_net_saving_percent') else
            Code.ACCEPTED)
    return Quote(reason is Code.ACCEPTED,reason.value,str(lower),str(lower+output),str(upper),str(gross),
        str((before-after)*config.money('input_usd_per_million')/1000000),str(execution),str(counts),str(penalty),
        str(net),str(zero),str(percent),str(ratio))
