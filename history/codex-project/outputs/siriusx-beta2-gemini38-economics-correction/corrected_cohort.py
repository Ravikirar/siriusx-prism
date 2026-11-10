"""Smaller synthetic draft. Native tokens MUST be measured before qualification.

27 units aim at 3100--3300 native input tokens. This is a construction target,
not a tokenizer calibration or a fixed-offset prediction. No live receipt yet.
"""
from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP

import cohort
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.strategies.base import clone_payload
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.enums import Strategy


def request(ratio):
    original = cohort.request(ratio)
    distinct = f.distinct(original)['retrieved_documents']
    units = 27
    duplicate_count = int((Decimal(units) * ratio / 100).to_integral_value(rounding=ROUND_HALF_UP))
    documents = []
    for i, doc in enumerate(distinct[:units-duplicate_count]):
        documents.append(clone_payload(doc))
        if i < duplicate_count:
            documents.append(clone_payload(doc))
    original['retrieved_documents'] = documents
    return original


def context(original, before, after):
    ctx = cohort.context(original, before, after)
    estimate = estimate_strategy(ctx.features, ctx.pricing, ctx.capabilities, ctx.policy,
        StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after, output_tokens=512,
            infrastructure_cost_usd=.0000033, added_latency_ms=100,
            latency_cost_per_ms_usd=.000001, quality_failure_probability=0, quality_confidence=1))
    return replace(ctx, decision=plan_request(ctx.features, ctx.pricing, ctx.capabilities, ctx.policy, (estimate,)))
