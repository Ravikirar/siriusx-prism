"""Offline paired qualification; real auth/controls/planner/checks, sealed mock IO.

No real provider client is constructed. No socket, key or content logging.
The original isolated algorithm is reproduced with unchanged core functions;
the VERY_LARGE extension is an offline fixture, not expanded beta admission.
"""
import argparse
import asyncio
from dataclasses import asdict, replace
from decimal import Decimal
import json
import logging
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(ROOT/'outputs/siriusx-beta2-remediation'),
    str(ROOT/'outputs/siriusx-beta2'), str(ROOT/'outputs/siriusx-beta')]

import httpx
from profile_path import MockProvider, Trace, TRACE, measured_app, MOCK_RULES
from siriusx_beta2.app import BetaService
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2.cache_applicability import CacheRequestMetadata, classify_cache
from siriusx_beta2.economics import quote_uncached
from siriusx_beta2.telemetry import record
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.analyzer import analyze_request, AnalysisContext
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy, ReasonCode
from siriusx_optimizer.planner import plan_request, fallback_decision
from siriusx_optimizer.plugins import PluginSpec
from siriusx_optimizer.plugins.models import PluginLimits
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from probe_common import Job, Timings, fixture, stats, MAX_NATIVE_BYTES
from kernel import TrustedRunner, Stopped
from light_probe import ObservedSupervisor, observe_core


class InvestigationService(BetaService):
    def __init__(self, directory, cohort, path, detailed):
        self.job, self.path, self.detailed = Job(cohort), path, detailed
        self.runner = TrustedRunner()
        self.timings = Timings()
        super().__init__(directory, provider=MockProvider(), provider_key='TEST_DATA_ONLY',
            supervisor=ObservedSupervisor(PluginLimits(plugin_max_concurrency=1,
                plugin_max_queue_depth=2, plugin_execution_timeout_ms=2000, max_ipc_bytes=2*1024*1024)))

    def authorize(self, request):
        with self.timings.span('authentication'):
            return super().authorize(request)

    async def close(self):
        self.runner.close()
        await super().close()

    async def run(self, rid, client, case, stream, bypass, disconnected, *, request_started=None):
        t = self.timings
        started = TRACE.get().points['arrival']
        with t.span('privacy_spend_preflight'):
            self.controls.check(require_live=True)
            self.ledger.admit(rid)
        with t.span('parent_fixture_serialization'):
            original, _ = fixture(self.job)
            native = f.native(f.render(original))
            if len(f.p.encode(native)) > MAX_NATIVE_BYTES:
                raise BetaError(Code.INVALID_REQUEST, 413)
        with t.span('token_count_original'):
            before = await self.dispatch(rid, self.config.money('count_reservation_usd'),
                lambda: self.provider.count(native, self._provider_key), client_id=client, case=case,
                disconnected=disconnected)
        classification = classify_cache(CacheRequestMetadata('LOCAL_MOCK', self.config.model, 'SEALED_OFFLINE',
            input_tokens=before, exact_input_count=True, explicit_cache_attached=False), MOCK_RULES)
        assert classification.missing_accounting_bypass_allowed and not classification.live_evidence
        optimized, value = original, {}
        with t.span('worker_execution_total'):
            if self.path == 'isolated':
                spec = PluginSpec(module='light_probe' if self.detailed else 'kernel', function='transform')
                outcome = await asyncio.to_thread(self.supervisor.call, spec, asdict(self.job))
                value = outcome.value if outcome.success else {}
            else:
                observations = {}
                try:
                    if self.detailed:
                        with observe_core(observations):
                            value = await self.runner.run(self.job)
                    else:
                        value = await self.runner.run(self.job)
                    value['timings'].update(observations)
                except (Stopped, TimeoutError) as error:
                    value = dict(error.metadata if type(error) is Stopped else self.runner.last_observation)
                    value.update(quality='UNKNOWN', reason='LATENCY_BUDGET_EXCEEDED')
                    value.setdefault('timings', {}).update(observations)
        quality = value.get('quality') == 'PASS'
        child = value.get('timings', {})
        for key, duration in child.items():
            t.values['child_' + key] = duration
        t.values['worker_execution'] = value.get('transform_ms')
        if self.path == 'isolated':
            t.values.update(self.supervisor.timings.values)
            wait = t.values.get('worker_result_wait', 0)
            t.values['serialization_ipc'] = ((t.values.get('request_serialization', 0) +
                t.values.get('ipc_send', 0) + max(0, wait - t.values['worker_execution']))
                if t.values['worker_execution'] is not None else None)
            t.values['process_ipc_overhead'] = (max(0, t.values['supervisor_total'] - t.values['worker_execution'])
                if t.values['worker_execution'] is not None else None)
        else:
            for key in ('worker_lease_startup', 'worker_module_load_wait', 'request_serialization',
                        'result_deserialization', 'worker_cleanup', 'serialization_ipc', 'process_ipc_overhead'):
                t.values[key] = 0
        with t.span('parent_reconstruct_serialization'):
            if quality:
                optimized = (f.distinct(original) if self.path == 'isolated' else value.pop('transformed_request'))
                # Both branches enforce equality to the same expected closed fixture.
                assert optimized == f.distinct(original)
            candidate = f.native(f.render(optimized))
        with t.span('token_recount'):
            after = await self.dispatch(rid, self.config.money('count_reservation_usd'),
                lambda: self.provider.count(candidate, self._provider_key), client_id=client, case=case,
                disconnected=disconnected)
        with t.span('parent_analysis_planning_setup'):
            caps = ProviderCapabilities(provider='LOCAL_MOCK', model=self.config.model, supports_prompt_cache=False,
                supports_native_compaction=False, supports_streaming=True, supports_tools=True,
                supports_vision=False, context_window=1048576, cache_minimum_tokens=0, cache_requires_exact_prefix=False)
            pricing = ProviderPricing(provider='LOCAL_MOCK', model=self.config.model,
                input_cost_per_million=.25, cached_input_cost_per_million=.025, output_cost_per_million=1.5)
            rules = replace(default_policy(), minimum_net_saving_usd=float(self.config.minimum_modelled_net_saving_usd),
                minimum_net_saving_percent=float(self.config.minimum_modelled_net_saving_percent),
                max_added_latency_ms=500, allow_context_pruning=False, allow_semantic_compression=False,
                allow_model_routing=False)
            features = analyze_request(original, capabilities=caps, policy=rules,
                context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True))
            features = replace(features, original_input_tokens=before, dynamic_tokens=before-features.stable_prefix_tokens)
        added = (perf_counter() - started) * 1000
        with t.span('post_transform_repricing'):
            q = quote_uncached(self.config, before, after, added, classification,
                quality='PASS' if quality else 'UNKNOWN').metadata()
            if quality:
                estimate = estimate_strategy(features, pricing, caps, rules, StrategyProjection(
                    strategy=Strategy.DEDUPLICATE, input_tokens=after, output_tokens=512,
                    cacheable_input_tokens=0, cache_hit_probability=0,
                    infrastructure_cost_usd=float(Decimal(q['execution_usd'])+Decimal('.002')),
                    added_latency_ms=added, latency_cost_per_ms_usd=.000001,
                    quality_failure_probability=0, quality_confidence=1))
                decision = plan_request(features, pricing, caps, rules, (estimate,))
            else:
                decision = fallback_decision(features, pricing, caps, rules, ReasonCode.QUALITY_BELOW_FLOOR)
        use = quality and q['accepted'] and decision.selected_strategy is Strategy.DEDUPLICATE
        with t.span('final_privacy_spend_gate'):
            self.controls.check(require_live=True)
            self.parent_ledger.check()
            self.auth.authorize_client(client, case)
        preprovider = (perf_counter() - started) * 1000
        # The final elapsed gate includes repricing and the last routing check.
        if preprovider > 500:
            use = False
        forwarded = candidate if use else native
        # Reserve the original upper bound, permitting a final latency rejection
        # to use safe raw fallback without an under-reserved target call.
        reserve = (Decimal(before)*self.config.money('input_usd_per_million')+
            512*self.config.money('output_usd_per_million'))/1000000
        ready_at = perf_counter()
        async def send_mock():
            nonlocal use, forwarded
            if (perf_counter()-started)*1000 > 500:
                use, forwarded = False, native
            return await self.provider.generate(forwarded, self._provider_key, stream)
        text, counts, model, _, _ = await self.dispatch(rid, reserve, send_mock,
            client_id=client, case=case, disconnected=disconnected)
        provider_start = TRACE.get().points['provider_start']
        t.values['generation_dispatch_preflight'] = (provider_start-ready_at)*1000
        t.values['optimization_ready'] = preprovider
        preprovider = (provider_start-started)*1000
        assert f.output_quality(text)
        with t.span('telemetry'):
            self.journal.write(record(rid, client, strategy='DEDUPLICATE' if use else 'NO_OP',
                reason_code=Code.ACCEPTED.value if use else Code.LATENCY.value if preprovider > 500 else Code.SAVING.value,
                input_tokens_before=before, input_tokens_after=after if use else before,
                duplicate_tokens_removed=before-after if use else 0, duplicate_ratio=q['duplicate_ratio'],
                added_latency_ms=preprovider, total_latency_ms=(perf_counter()-started)*1000,
                provider_cost_before=q['baseline_lower_usd'],
                provider_cost_after=q['optimized_upper_usd'] if use else q['baseline_lower_usd'],
                execution_cost=q['execution_usd'], diagnostic_count_reservations='0.002',
                modelled_net_saving=q['modelled_net_lower_usd'] if use else '-0.002',
                quality_status='PASS', fallback_action='RAW_FORWARD' if not quality else 'NONE',
                **classification.metadata()))
        t.values['total_preprovider'] = preprovider
        # Conservative qualification also includes the durable metadata write,
        # although the actual gateway writes this after provider completion.
        t.values['total_preprovider_plus_telemetry'] = preprovider + t.values['telemetry']
        self.observation = {'quality': value.get('quality', 'UNKNOWN'), 'revalidated':
            value.get('post_execution_repriced', False), 'selected': use,
            'input_tokens': before, 'candidate_tokens': after, 'net_usd': q['modelled_net_lower_usd']}
        return text, counts, model


async def bench(cohort, path, samples, directory, detailed):
    service = InvestigationService(directory, cohort, path, detailed)
    identity, token = str(uuid4()), 'TEST_DATA_'+'x'*43
    service.auth.enroll(identity, token, f.CASES)
    service.controls.set(live_approved=True)  # disposable MOCK controls only
    rows = []
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=measured_app(service, False)),
            base_url='http://offline.test', trust_env=False,
            headers={'Authorization': 'Bearer '+identity+'.'+token}) as client:
            for i in range(samples):
                # Only disposable MOCK ledgers; timer excludes preparing a trial.
                with service.ledger._connect() as db:
                    db.execute('DELETE FROM dispatch')
                    db.execute('DELETE FROM admission')
                service.admission.rates.clear()
                service.timings = Timings()
                trace = Trace(False)
                current = TRACE.set(trace)
                response = await client.post('/v1/chat/completions', json={'case': 'LARGE_40', 'stream': bool(i%2)})
                TRACE.reset(current)
                if response.status_code != 200:
                    failure = service.journal.records()[-1]
                    (HERE/f'{directory.name}-interrupted.json').write_text(json.dumps({
                        'completed_rows':rows, 'failed_sample':i+1, 'http_status':response.status_code,
                        'fixed_reason':failure['reason_code'], 'partial_timings':service.timings.values,
                        'qualified':False, 'network_calls':0},indent=2),encoding='utf-8')
                    raise ValueError('OFFLINE_BENCHMARK_FAILED')
                total = (trace.points['final_body']-trace.points['arrival'])*1000
                rows.append({'cohort': cohort, 'path': path, 'sample': i+1, 'cold': i == 0,
                    'stream': bool(i%2), 'full_response_ms': total, 'timings': service.timings.values,
                    'complete_dispatch_timing': 'generation_dispatch_preflight' in service.timings.values,
                    **service.observation, 'network_calls': 0})
                if (i+1)%25 == 0 or samples < 25:
                    (HERE/f'{directory.name}-checkpoint.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
                    print(json.dumps({'cohort': cohort, 'path': path, 'done': i+1,
                        'preprovider_ms': round(service.timings.values['total_preprovider'], 3),
                        'quality': service.observation['quality']}), flush=True)
    finally:
        await service.close()
    return rows


async def run(args):
    rows = []
    for cohort in ('MEDIUM', 'LARGE', 'VERY_LARGE'):
        # Rotate ordering across independent repeated runs; no concurrent load.
        for path in (('isolated', 'trusted') if args.run%2 else ('trusted', 'isolated')):
            rows.extend(await bench(cohort, path, args.samples,
                ROOT/'work/beta2-dedupe-investigation'/f'{args.label}-{cohort}-{path}', args.detailed))
            (HERE/f'{args.label}-completed-cohorts.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    summary = {}
    for cohort in ('MEDIUM', 'LARGE', 'VERY_LARGE'):
        summary[cohort] = {}
        for path in ('isolated', 'trusted'):
            part = [r for r in rows if r['cohort'] == cohort and r['path'] == path]
            keys = sorted(set().union(*(r['timings'] for r in part)))
            summary[cohort][path] = {'samples': len(part), 'quality_pass': sum(r['quality']=='PASS' for r in part),
                'revalidated': sum(r['revalidated'] for r in part), 'selected': sum(r['selected'] for r in part),
                'stages': {k: stats([r['timings'][k] for r in part
                    if k in r['timings'] and r['timings'][k] is not None]) for k in keys
                    if any(r['timings'].get(k) is not None for r in part)},
                'stage_missing_samples': {k: sum(r['timings'].get(k) is None for r in part) for k in keys},
                'full_response_ms': stats([r['full_response_ms'] for r in part])}
    summary['method'] = {'live_calls': 0, 'network_calls': 0, 'rc1_changed': False,
        'gemini_classification_changed': False, 'counter': 'TEST_DATA_UTF8_BYTES_DIVIDED_BY_5',
        'raw_content_recorded': False, 'cold_samples_included': True, 'detailed': args.detailed,
        'worker': 'ORIGINAL_ISOLATED_ALGORITHM_WITH_COARSE_TIMER_BOUNDARIES',
        'trusted': 'CLOSED_OFFLINE_PROTOTYPE_NOT_INSTALLED_OR_ENABLED',
        'very_large': 'OFFLINE_EXTENSION_ONLY_1200_UNITS_WITHIN_65000_MOCK_TOKEN_CAP',
        'gate': 'WORST_COHORT_P95_TOTAL_PREPROVIDER_PLUS_TELEMETRY_ALL_RUNS',
        'durable_telemetry_location': 'POST_PROVIDER_TIMED_SEPARATELY_AND_ADDED_CONSERVATIVELY'}
    (HERE/f'{args.label}-samples.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    (HERE/f'{args.label}-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(json.dumps({c:{p:summary[c][p]['stages']['total_preprovider_plus_telemetry']
        for p in ('isolated', 'trusted')} for c in ('MEDIUM', 'LARGE', 'VERY_LARGE')}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--run', type=int, default=1)
    parser.add_argument('--label', required=True)
    parser.add_argument('--detailed', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.samples <= 100 or not args.label.replace('-', '').isalnum() or args.run not in (1,2,3):
        raise ValueError('OFFLINE_ARGUMENT_INVALID')
    logging.disable(logging.CRITICAL)
    # Scoped Windows power request only. No persistent power setting, display
    # wake/lock change or production behavior. Released even on failed probes.
    import ctypes
    awake = ctypes.windll.kernel32.SetThreadExecutionState(0x80000001) if sys.platform == 'win32' else 0
    try:
        asyncio.run(run(args))
    finally:
        if awake:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
