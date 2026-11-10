"""Runtime gates for the six receipt-bound synthetic workloads only."""
from dataclasses import replace
from hashlib import sha256
from time import perf_counter

from siriusx_beta2 import fixtures
from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.plugins import PluginSpec, PluginSupervisor
from siriusx_optimizer.plugins.models import PluginCode, failure
from siriusx_optimizer.strategies.base import clone_payload, verify_transform
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.tool_integrity import validate_tool_transform

from . import beta_tranche as beta
from . import calibration, count_only, mini_policy
from . import high_duplicate_cohort as cohort
from . import native_protocol as protocol

ALLOWED = frozenset((2, 3, 5, 6, 8, 9))


class LiveReadySupervisor(mini_policy.ReadyOnlySupervisor):
    def call(self, spec, value, **kwargs):
        if type(spec) is not PluginSpec or (spec.module, spec.function) != ('siriusx_beta2_stage7.live_worker', 'transform'):
            raise ValueError('LIVE_CALLBACK_FORBIDDEN')
        # Parent class enforces READY-only leasing, queue depth and process limits.
        if not self.ready():
            return failure(PluginCode.CAPACITY_EXHAUSTED, spec.plugin_type, 0)
        return PluginSupervisor.call(self, spec, value, **kwargs)


def prepare(index, native_before, native_after, before, after, supervisor, *, guard, cancelled=None):
    if type(index) is not int or index not in ALLOWED:
        raise calibration.Stop('CANDIDATE_BINDING_CHANGED')
    started = perf_counter()
    guard()
    _, _, original = beta.candidate(index, cohort)
    ctx = cohort.context(original)
    admission = beta.qualify_exact(native_before, native_after, before, after,
        count_only, quality='PASS', capacity_ready=supervisor.ready(), added_ms=100)
    if not admission.get('eligible') or admission.get('actual_tokens_removed', 0) < 2000:
        raise calibration.Stop('OPTIMIZATION_GATE_NOT_PASSED')
    stable = min(ctx.features.stable_prefix_tokens, before['tokens'])
    features = replace(ctx.features, original_input_tokens=before['tokens'],
        stable_prefix_tokens=stable, dynamic_tokens=before['tokens'] - stable)
    projection = StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after['tokens'],
        output_tokens=512, cacheable_input_tokens=0, cache_hit_probability=0,
        infrastructure_cost_usd=.0000033, added_latency_ms=100,
        latency_cost_per_ms_usd=.000001, quality_failure_probability=0, quality_confidence=1)
    estimate = estimate_strategy(features, ctx.pricing, ctx.capabilities, ctx.policy, projection)
    decision = plan_request(features, ctx.pricing, ctx.capabilities, ctx.policy, (estimate,))
    if decision.selected_strategy is not Strategy.DEDUPLICATE:
        raise calibration.Stop('OPTIMIZATION_GATE_NOT_PASSED')
    remaining = 500 - (perf_counter() - started) * 1000
    if remaining <= 0 or not supervisor.ready():
        raise calibration.Stop('LATENCY_GATE_FAIL')
    try:
        outcome = supervisor.call(PluginSpec(module='siriusx_beta2_stage7.live_worker', function='transform'),
            {'index': index}, timeout_ms=remaining, cancelled=cancelled)
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        guard()
        raise calibration.Stop('OPTIMIZER_FAILED') from None
    guard()
    if not outcome.success:
        raise calibration.Stop('OPTIMIZER_FAILED')
    value = outcome.value
    if type(value) is not dict or value.get('quality') != 'PASS':
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    indices = value.get('removed_indices')
    if (type(indices) is not list or not indices or any(type(i) is not int for i in indices)
            or indices != sorted(set(indices))
            or any(i not in ctx.chunk_permissions.deduplicate_indices for i in indices)
            or value.get('network_calls') != 0 or value.get('post_execution_repriced') is not True):
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    transformed = clone_payload(original)
    removed = frozenset(indices)
    transformed['retrieved_documents'] = [doc for i, doc in enumerate(original['retrieved_documents']) if i not in removed]
    if transformed != fixtures.distinct(original):
        raise calibration.Stop('QUALITY_INTEGRITY_FAIL')
    verify_transform(original, transformed, ctx, Strategy.DEDUPLICATE)
    if not validate_tool_transform(original, transformed, ctx.tool_protocol):
        raise calibration.Stop('TOOL_INTEGRITY_FAIL')
    outbound = cohort.native(transformed)
    if outbound != native_after or sha256(protocol.encode(outbound)).hexdigest() != after['body_sha256']:
        raise calibration.Stop('REQUEST_BODY_BINDING_FAIL')
    elapsed = (perf_counter() - started) * 1000
    revised = mini_policy.proof(native_before, outbound, before, after, elapsed,
        ready=supervisor.ready(), quality='PASS')
    if elapsed > 500:
        raise calibration.Stop('LATENCY_GATE_FAIL')
    if not revised.get('eligible') or revised.get('actual_tokens_removed', 0) < 2000:
        raise calibration.Stop('FINAL_ECONOMIC_GATE_FAIL')
    guard()
    final_elapsed = (perf_counter() - started) * 1000
    if final_elapsed > 500:
        raise calibration.Stop('LATENCY_GATE_FAIL')
    return outbound, {'strategy': 'DEDUPLICATE', 'reason': 'DEDUPLICATE_ACCEPTED',
        'quality': 'PASS', 'fallback_action': 'NONE', 'transform_ms': value['transform_ms'],
        'worker_ms': value['worker_ms'], 'capacity_ready': True,
        'optimization_ms': final_elapsed, 'economic_quote': revised}
