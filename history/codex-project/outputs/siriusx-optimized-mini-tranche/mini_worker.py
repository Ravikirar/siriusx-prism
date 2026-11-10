"""Closed public synthetic jobs, behind the unchanged one-shot OS supervisor."""
from time import perf_counter

import high_duplicate_cohort as h
from integrity_snapshot import prepare_integrity_snapshot, checked_integrity
from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.strategies import DeduplicateStrategy

DENSITIES = {65: 75, 70: 70, 75: 75}


def original(case):
    if type(case) is not int or case not in DENSITIES:
        raise ValueError('MINI_CASE_INVALID')
    return h.request(case, density=DENSITIES[case], units=28)


def transform(job):
    if type(job) is not dict or set(job) != {'case'}:
        raise ValueError('MINI_JOB_INVALID')
    started = perf_counter()
    before = original(job['case'])
    ctx = h.context(before)
    if ctx.decision.selected_strategy is not Strategy.DEDUPLICATE:
        return dict(quality='UNKNOWN', reason='PLANNER_NO_OP')
    snapshot = prepare_integrity_snapshot(before, ctx)
    execution_started = perf_counter()
    result = DeduplicateStrategy().execute(before, ctx)
    transform_ms = (perf_counter()-execution_started)*1000
    if not result.success:
        return dict(quality='UNKNOWN', reason='OPTIMIZER_FAILED')
    evaluation, delta = checked_integrity(before, result.transformed_request, ctx, snapshot=snapshot)
    gate = FallbackController().handle_execution(result, ctx.features, ctx.pricing,
        ctx.capabilities, ctx.policy, destination_route_allowed=True, evaluation=evaluation)
    if not gate.use_optimized or delta is None:
        return dict(quality='FAIL', reason='QUALITY_BELOW_FLOOR')
    return dict(quality='PASS', reason='DEDUPLICATE_ACCEPTED',
        removed_indices=list(delta.removed_unit_ids), transform_ms=transform_ms,
        worker_ms=(perf_counter()-started)*1000,
        post_execution_repriced=result.diagnostics.revised_economics is not None,
        network_calls=0)
