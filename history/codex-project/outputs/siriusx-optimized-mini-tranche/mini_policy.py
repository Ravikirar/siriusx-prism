"""Metadata admission plus existing planner, executor and integrity checks."""
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from time import perf_counter, monotonic

import calibration
import count_only
import economics_correction as e
import high_duplicate_cohort as h
import mini_worker
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.enums import Strategy, ReasonCode
from siriusx_optimizer.planner import plan_request, fallback_decision
from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec
from siriusx_optimizer.plugins.models import PluginCode, PluginLimits, failure
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.strategies.base import clone_payload, verify_transform
from siriusx_optimizer.tool_integrity import validate_tool_transform


class ReadyOnlySupervisor(PluginSupervisor):
    """Stricter staging admission: never wait for startup in a request."""
    def __init__(self):
        super().__init__(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0,
            plugin_execution_timeout_ms=2000, max_ipc_bytes=2*1024*1024))

    def ready(self):
        with self._condition:
            return (not self._closed.is_set() and self._inflight == 0
                    and any(worker.process.is_alive() for worker in self._idle))

    def _lease_idle(self, deadline, cancelled):
        with self._condition:
            if self._closed.is_set() or (cancelled and cancelled.is_set()) or monotonic() >= deadline:
                return None
            worker = self._idle.pop(0) if self._idle else None
            self._condition.notify_all()
        if worker is not None and not worker.process.is_alive():
            self._stop_idle(worker)
            return None
        return worker

    def call(self, spec, value, **kwargs):
        if type(spec) is not PluginSpec or (spec.module, spec.function) != ('mini_worker', 'transform'):
            raise ValueError('MINI_CALLBACK_FORBIDDEN')
        if not self.ready():
            return failure(PluginCode.CAPACITY_EXHAUSTED, spec.plugin_type, 0)
        return super().call(spec, value, **kwargs)


def proof(original, transformed, before, after, elapsed_ms=100, *, ready=True, quality='PASS'):
    return count_only.qualify(original, transformed, before, after,
        added_ms=elapsed_ms, capacity_ready=ready, quality=quality)


def prepare(case, native_before, native_after, before, after, supervisor, *, guard=None):
    guard = calibration.guard if guard is None else guard
    started = perf_counter()
    guard()  # CURRENT privacy/route control before any transformation/fallback.
    original = mini_worker.original(case)
    ctx = h.context(original)
    def no_op(reason):
        guard()
        return native_before, dict(strategy='NO_OP', reason=reason, quality='UNKNOWN',
            fallback_action='RAW_FORWARD', transform_ms=0,
            optimization_ms=(perf_counter()-started)*1000, capacity_ready=False)
    admission = proof(native_before, native_after, before, after, ready=supervisor.ready())
    if not admission.get('eligible'):
        return no_op(admission['reason'])
    # Pure planner receives only metadata, native counts and configured costs.
    stable = min(ctx.features.stable_prefix_tokens, before['tokens'])
    features = replace(ctx.features, original_input_tokens=before['tokens'],
        stable_prefix_tokens=stable, dynamic_tokens=before['tokens']-stable)
    projection = StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after['tokens'],
        output_tokens=512, cacheable_input_tokens=0, cache_hit_probability=0,
        infrastructure_cost_usd=.0000033, added_latency_ms=100,
        latency_cost_per_ms_usd=.000001, quality_failure_probability=0, quality_confidence=1)
    estimate = estimate_strategy(features, ctx.pricing, ctx.capabilities, ctx.policy, projection)
    decision = plan_request(features, ctx.pricing, ctx.capabilities, ctx.policy, (estimate,))
    if decision.selected_strategy is not Strategy.DEDUPLICATE:
        return no_op(decision.reason_code.value)
    remaining = 500-(perf_counter()-started)*1000
    if remaining <= 0:
        raise calibration.Stop('LATENCY_GATE_FAIL')
    try:
        outcome = supervisor.call(PluginSpec(module='mini_worker', function='transform'),
            {'case': case}, timeout_ms=remaining)
    except Exception:
        guard()
        fallback = fallback_decision(features, ctx.pricing, ctx.capabilities, ctx.policy, ReasonCode.OPTIMIZER_FAILED)
        if fallback.selected_strategy is Strategy.STOP:
            raise calibration.Stop('OPTIMIZER_FAILED_ROUTE_BLOCKED') from None
        return no_op('OPTIMIZER_FAILED')
    guard()
    if not outcome.success:
        if (perf_counter()-started)*1000 > 500:
            raise calibration.Stop('LATENCY_GATE_FAIL')
        return no_op(outcome.failure.code.value)
    value = outcome.value
    if type(value) is not dict or value.get('quality') != 'PASS':
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    indices = value.get('removed_indices')
    if (type(indices) is not list or not indices or any(type(i) is not int for i in indices)
            or indices != sorted(set(indices)) or any(i not in ctx.chunk_permissions.deduplicate_indices for i in indices)
            or value.get('network_calls') != 0 or value.get('post_execution_repriced') is not True):
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    transformed = clone_payload(original)
    removed = frozenset(indices)
    transformed['retrieved_documents'] = [doc for i, doc in enumerate(original['retrieved_documents']) if i not in removed]
    if transformed != f.distinct(original):
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    verify_transform(original, transformed, ctx, Strategy.DEDUPLICATE)
    if not validate_tool_transform(original, transformed, ctx.tool_protocol):
        raise calibration.Stop('TOOL_INTEGRITY_FAIL')
    outbound = h.native(transformed)
    if outbound != native_after or sha256(p.encode(outbound)).hexdigest() != after['body_sha256']:
        raise calibration.Stop('REQUEST_BODY_BINDING_FAIL')
    elapsed = (perf_counter()-started)*1000
    revised = proof(native_before, outbound, before, after, elapsed)
    if elapsed > 500:
        raise calibration.Stop('LATENCY_GATE_FAIL')
    if not revised.get('eligible'):
        return no_op(revised['reason'])
    guard()
    return outbound, dict(strategy='DEDUPLICATE', reason='DEDUPLICATE_ACCEPTED',
        quality='PASS', fallback_action='NONE', transform_ms=value['transform_ms'],
        worker_ms=value['worker_ms'], capacity_ready=True,
        optimization_ms=(perf_counter()-started)*1000, economic_quote=revised)


def pair_economics(direct, optimized, before, after, elapsed_ms, native_original):
    if direct['usage']['promptTokenCount'] != before['tokens'] or optimized['usage']['promptTokenCount'] != after['tokens']:
        raise calibration.Stop('INPUT_ACCOUNTING_MISMATCH')
    if direct['model'] != optimized['model']:
        raise calibration.Stop('MODEL_PARITY_FAIL')
    applicability = e.classify(native_original, before)
    result = e.quote(before['tokens'], after['tokens'], elapsed_ms, applicability)
    if not result['accepted']:
        raise calibration.Stop('POST_DISPATCH_ECONOMIC_GATE_FAIL')
    result['verified_input_gross_percent'] = str(Decimal(result['provider_gross_saving_usd']) /
        Decimal(result['baseline_input_usd'])*100)
    result['output_cost_direct_usd'] = str(Decimal(direct['usage']['candidatesTokenCount']+
        (direct['usage']['thoughtsTokenCount'] or 0))*e.LIMITS.money('output_usd_per_million')/1000000)
    result['output_cost_optimized_usd'] = str(Decimal(optimized['usage']['candidatesTokenCount']+
        (optimized['usage']['thoughtsTokenCount'] or 0))*e.LIMITS.money('output_usd_per_million')/1000000)
    result['cache_economics'] = 'UNVERIFIED_NO_CACHE_SAVING_CLAIM'
    return result
