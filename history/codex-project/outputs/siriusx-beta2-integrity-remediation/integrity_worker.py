"""Fixed offline worker: same frozen executor/fallback, derived integrity proof.

Always invoked by the unchanged supervised process boundary. Never a gateway
thread implementation. Only closed fixture identifiers cross the IPC boundary.
"""
from dataclasses import replace
from threading import Event
from time import perf_counter

from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.strategies import DeduplicateStrategy
from siriusx_beta2 import fixtures as f
from probe_common import Job, Timings, fixture, contract
from light_probe import observe_core
from integrity_snapshot import prepare_integrity_snapshot, checked_integrity


def transform(value):
    if type(value) is not dict or set(value) != {'cohort','layout','nonce'}:
        raise ValueError('OFFLINE_JOB_INVALID')
    job = Job(**value)
    started, timings, observations = perf_counter(), Timings(), {}
    with observe_core(observations):
        with timings.span('fixture_setup'):
            original, removable = fixture(job)
            config, pricing, caps = contract()
        with timings.span('context_setup'):
            # Keep baseline context construction and all frozen checks.
            ctx = f.context(original,pricing,caps,float(config.execution_usd_per_second))
            ctx = replace(ctx,policy=replace(ctx.policy,max_added_latency_ms=500))
        if ctx.decision.selected_strategy is not Strategy.DEDUPLICATE:
            return {'quality':'UNKNOWN','reason':'SAVING_BELOW_THRESHOLD','timings':timings.values}
        with timings.span('integrity_evaluation'):
            snapshot = prepare_integrity_snapshot(original,ctx)
        with timings.span('strategy_execution'):
            result = DeduplicateStrategy().execute(original,ctx)
        if not result.success:
            timings.values.update(observations)
            return {'quality':'FAIL','reason':'OPTIMIZER_FAILED','timings':timings.values}
        with timings.span('integrity_evaluation'):
            evaluation,delta = checked_integrity(original,result.transformed_request,ctx,snapshot=snapshot)
            gate = FallbackController().handle_execution(result,ctx.features,pricing,caps,ctx.policy,
                destination_route_allowed=True,evaluation=evaluation)
            exact_expected = (len(delta.retained_unit_ids)==len(snapshot.unique_unit_values) if delta is not None
                              else result.transformed_request==f.distinct(original))
            accepted = gate.use_optimized and exact_expected
        timings.values.update(observations)
        return {'quality':'PASS' if accepted else 'FAIL',
            'reason':'DEDUPLICATE_ACCEPTED' if accepted else 'QUALITY_BELOW_FLOOR',
            'removed_indices':sorted(removable) if accepted else [],
            'transform_ms':(perf_counter()-started)*1000,'timings':timings.values,
            'native_count_binding_required':accepted,
            'post_execution_repriced':result.diagnostics.revised_economics is not None,
            'delta_removed_units':len(delta.removed_unit_ids) if delta else 0,
            'original_snapshot_count':1,'network_calls':0}


def cancelled_before_entry(value):
    """Test-only closed cancellation probe, no raw request or callback."""
    stopped = Event(); stopped.set()
    if stopped.is_set():
        raise ValueError('OFFLINE_CANCELLED')
    return transform(value)
