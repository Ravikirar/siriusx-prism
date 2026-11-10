"""Fixed, synthetic-only deduplication job for the supervised beta worker."""
from time import perf_counter

from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.strategies import DeduplicateStrategy

from . import beta_tranche as beta
from . import high_duplicate_cohort as cohort
from .integrity_snapshot import checked_integrity, prepare_integrity_snapshot

ALLOWED = frozenset((2, 3, 5, 6, 8, 9))


def transform(job):
    if type(job) is not dict or set(job) != {'index'} or type(job['index']) is not int or job['index'] not in ALLOWED:
        raise ValueError('LIVE_JOB_INVALID')
    started = perf_counter()
    _, _, original = beta.candidate(job['index'], cohort)
    ctx = cohort.context(original)
    if ctx.decision.selected_strategy is not Strategy.DEDUPLICATE:
        return {'quality': 'UNKNOWN', 'reason': 'PLANNER_NO_OP'}
    snapshot = prepare_integrity_snapshot(original, ctx)
    execution_started = perf_counter()
    result = DeduplicateStrategy().execute(original, ctx)
    transform_ms = (perf_counter() - execution_started) * 1000
    if not result.success:
        return {'quality': 'UNKNOWN', 'reason': 'OPTIMIZER_FAILED'}
    evaluation, delta = checked_integrity(original, result.transformed_request, ctx, snapshot=snapshot)
    gate = FallbackController().handle_execution(result, ctx.features, ctx.pricing,
        ctx.capabilities, ctx.policy, destination_route_allowed=True, evaluation=evaluation)
    if not gate.use_optimized or delta is None:
        return {'quality': 'FAIL', 'reason': 'QUALITY_BELOW_FLOOR'}
    return {'quality': 'PASS', 'reason': 'DEDUPLICATE_ACCEPTED',
        'removed_indices': list(delta.removed_unit_ids), 'transform_ms': transform_ms,
        'worker_ms': (perf_counter() - started) * 1000,
        'post_execution_repriced': result.diagnostics.revised_economics is not None,
        'network_calls': 0}
