"""Offline candidate for a CLOSED trusted internal job, never a live feature.

This interface cannot accept content, code or callback configuration. Fixed
SiriusX functions operate on a finite fictional fixture domain. Custom callbacks
are still dispatched by RC1's unmodified supervised process implementation.
Deadlines/cancellation are cooperative between bounded owned stages; unlike an
external process, Python threads are not forcibly killed.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import BoundedSemaphore, Event
from time import perf_counter

from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.strategies import DeduplicateStrategy
from siriusx_beta2 import fixtures as f
from probe_common import Job, Timings, contract, fixture, linear_context, require_job


class Stopped(Exception):
    def __init__(self, metadata=None):
        self.metadata = metadata or {}
        super().__init__('OFFLINE_INTERNAL_STOPPED')


def _execute(job, cancelled, *, linear=True, enforce_deadline=True):
    require_job(job)
    if type(cancelled) is not Event:
        raise ValueError('OFFLINE_JOB_INVALID')
    started, timings = perf_counter(), Timings()
    def checkpoint():
        if cancelled.is_set() or enforce_deadline and (perf_counter() - started) * 1000 > 500:
            raise Stopped({'timings': dict(timings.values), 'transform_ms': (perf_counter()-started)*1000})
    checkpoint()
    with timings.span('fixture_setup'):
        original, removable = fixture(job)
        config, pricing, caps = contract()
    checkpoint()
    with timings.span('context_setup'):
        context = (linear_context(original, removable, pricing, caps, config.execution_usd_per_second)
                   if linear else f.context(original, pricing, caps, float(config.execution_usd_per_second)))
        context = replace(context, policy=replace(context.policy, max_added_latency_ms=500))
    checkpoint()
    if context.decision.selected_strategy is not Strategy.DEDUPLICATE:
        return {'quality': 'UNKNOWN', 'reason': 'SAVING_BELOW_THRESHOLD', 'timings': timings.values}
    with timings.span('strategy_execution'):
        result = DeduplicateStrategy().execute(original, context)
    checkpoint()
    if not result.success:
        return {'quality': 'FAIL', 'reason': 'OPTIMIZER_FAILED', 'timings': timings.values}
    with timings.span('integrity_evaluation'):
        evaluation = f.integrity(original, result.transformed_request, context)
        gate = FallbackController().handle_execution(result, context.features, pricing, caps, context.policy,
            destination_route_allowed=True, evaluation=evaluation)
        accepted = gate.use_optimized and result.transformed_request == f.distinct(original)
    checkpoint()
    elapsed = (perf_counter() - started) * 1000
    # transformed_request is ephemeral and never part of persisted evidence.
    return {'quality': 'PASS' if accepted else 'FAIL',
        'reason': 'DEDUPLICATE_ACCEPTED' if accepted else 'QUALITY_BELOW_FLOOR',
        'removed_indices': sorted(removable) if accepted else [],
        'transform_ms': elapsed, 'timings': timings.values,
        'native_count_binding_required': accepted,
        'post_execution_repriced': result.diagnostics.revised_economics is not None,
        'transformed_request': result.transformed_request if accepted else None}


class TrustedRunner:
    """One owned task, no queue, no callable argument, cancellation drains work."""
    def __init__(self):
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='offline-owned-dedupe')
        self._slot = BoundedSemaphore(1)
        self._closed = False
        self.active = 0
        self.last_observation = {}

    async def run(self, job):
        require_job(job)
        if self._closed or not self._slot.acquire(blocking=False):
            raise Stopped()
        self.active += 1
        stopped = Event()
        future = asyncio.get_running_loop().run_in_executor(self._executor, _execute, job, stopped)
        try:
            return await asyncio.wait_for(asyncio.shield(future), .5)
        except (asyncio.CancelledError, TimeoutError):
            stopped.set()
            # Never release admission while cancelled work still retains content.
            while not future.done():
                try:
                    await asyncio.shield(future)
                except asyncio.CancelledError:
                    continue
                except Stopped as error:
                    self.last_observation = error.metadata
                    break
            if future.done() and not future.cancelled():
                error = future.exception()  # fixed failure, no unhandled task log
                if type(error) is Stopped:
                    self.last_observation = error.metadata
            raise
        finally:
            self.active -= 1
            self._slot.release()

    def close(self):
        self._closed = True
        self._executor.shutdown(wait=True, cancel_futures=True)


def transform(value):
    """Equivalent old isolated worker, with coarse timing metadata only."""
    if type(value) is not dict or set(value) != {'cohort', 'layout', 'nonce'}:
        raise ValueError('OFFLINE_JOB_INVALID')
    result = _execute(Job(**value), Event(), linear=False, enforce_deadline=False)
    result.pop('transformed_request', None)
    return result
