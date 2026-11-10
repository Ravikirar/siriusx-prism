"""Private synthetic beta gateway. No arbitrary customer-content ingress."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
import secrets
from time import perf_counter
from threading import Event
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from siriusx_optimizer.plugins.models import PluginLimits, PluginSpec
from siriusx_optimizer.plugins.supervisor import PluginSupervisor
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.contracts import ProviderPricing, ProviderCapabilities
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.enums import PrivacyStatus, ReasonCode, FallbackAction
from siriusx_optimizer.planner import fallback_decision

from .config import BetaConfig
from .controls import Admission, AuthStore, Controls, SpendLedger, ParentLedgerGuard
from .errors import BetaError, Code
from .economics import quote
from . import fixtures as f
from . import protocol as p
from .provider import GeminiProvider
from .telemetry import MetadataJournal, record


class BetaService:
    def __init__(self, directory, config=None, *, provider=None, supervisor=None, provider_key=None):
        self.directory = Path(directory)
        self.config = config or BetaConfig()
        self.controls = Controls(self.directory / 'controls.json')
        self.parent_ledger = ParentLedgerGuard()
        self.auth = AuthStore(self.directory / 'auth-verifiers.json')
        self.ledger = SpendLedger(self.directory / 'spend.sqlite3', self.config)
        self.admission = Admission(self.config)
        self.journal = MetadataJournal(self.directory / 'metadata.jsonl')
        self.provider = provider or GeminiProvider(self.config)
        self.supervisor = supervisor or PluginSupervisor(PluginLimits(plugin_max_concurrency=1,
            plugin_max_queue_depth=2, plugin_execution_timeout_ms=self.config.worker_timeout_ms, max_ipc_bytes=2*1024*1024))
        # Only launcher-provided in-process credentials, never configuration,
        # IPC, URL, process args, provider objects or records.
        self._provider_key = provider_key

    async def close(self):
        self._provider_key = None
        self.supervisor.close()
        await self.provider.close()

    def authorize(self, request):
        if request.url.query or len(request.headers.getlist('authorization')) != 1:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        return self.auth.authenticate(request.headers.get('authorization'))

    async def observe(self, operation, disconnected, *, cancel_worker=None):
        """Cancel request-owned IO/worker work on disconnect; never retry it."""
        stopped=asyncio.Event()
        async def watch():
            while not stopped.is_set():
                if await disconnected():
                    raise BetaError(Code.CLIENT_DISCONNECTED,499)
                await asyncio.sleep(.05)
        operation_task=asyncio.create_task(operation)
        watcher=asyncio.create_task(watch())
        try:
            done,_=await asyncio.wait((operation_task,watcher),return_when=asyncio.FIRST_COMPLETED)
            if watcher in done:
                await watcher
            return await operation_task
        finally:
            # Starlette's nonblocking disconnect probe has its own cancellation
            # scope. A stop flag also terminates a probe that consumed cancel.
            stopped.set()
            if cancel_worker is not None:
                cancel_worker.set()
            for task in (operation_task,watcher):
                if not task.done():task.cancel()
            await asyncio.gather(operation_task,watcher,return_exceptions=True)

    async def dispatch(self, request_id, amount, operation, *, client_id, case, disconnected):
        self.controls.check(require_live=True)
        self.parent_ledger.check()
        self.auth.authorize_client(client_id, case)
        if await disconnected():
            raise BetaError(Code.CLIENT_DISCONNECTED,499)
        self.ledger.reserve(request_id, amount)
        # Recheck after durable reservation so rollback/privacy races cannot
        # use a previously cached allow decision. A refusal retains reserve.
        self.controls.check(require_live=True)
        self.auth.authorize_client(client_id, case)
        async def guarded_operation():
            # A spawned task may run after other ready tasks. Establish current
            # permission inside that task, immediately before provider entry.
            self.controls.check(require_live=True)
            self.parent_ledger.check()
            self.auth.authorize_client(client_id,case)
            return await operation()
        try:
            return await self.observe(asyncio.wait_for(guarded_operation(),self.config.provider_timeout_seconds),disconnected)
        except TimeoutError:
            raise BetaError(Code.TIMEOUT, 504) from None

    def raw_fallback(self, original, reason):
        flags = self.controls.check(require_live=True)
        pricing = ProviderPricing(provider='GEMINI', model=self.config.model,
            input_cost_per_million=float(self.config.input_usd_per_million),
            cached_input_cost_per_million=float(self.config.cached_input_usd_per_million),
            output_cost_per_million=float(self.config.output_usd_per_million))
        caps = ProviderCapabilities(provider='GEMINI', model=self.config.model, context_window=1048576,
            supports_tools=True, supports_streaming=True, supports_prompt_cache=True,
            supports_native_compaction=False, supports_vision=False, cache_minimum_tokens=1048576,
            cache_requires_exact_prefix=True)
        policy = default_policy()
        features = analyze_request(original, capabilities=caps, policy=policy,
            context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED if flags['privacy_allowed'] else PrivacyStatus.BLOCKED,
                                    original_route_allowed=flags['route_allowed']))
        decision = fallback_decision(features, pricing, caps, policy, ReasonCode(reason))
        if decision.fallback_action is not FallbackAction.RAW_FORWARD:
            raise BetaError(Code.PRIVACY, 403)
        return 'RAW_FORWARD'

    async def run(self, request_id, client_id, case, stream, bypass, disconnected, *, request_started=None):
        self.controls.check(require_live=True)
        if not self._provider_key:
            raise BetaError(Code.UPSTREAM, 503)
        self.ledger.admit(request_id)
        started = request_started if request_started is not None else perf_counter()
        nonce = secrets.token_hex(16)
        original, removable = f.fixture(case, nonce)
        native_original = f.native(f.render(original))
        key = self._provider_key
        before = await self.dispatch(request_id, self.config.money('count_reservation_usd'),
            lambda: self.provider.count(native_original, key),client_id=client_id,case=case,disconnected=disconnected)
        if before > self.config.maximum_request_tokens:
            raise BetaError(Code.INVALID_REQUEST, 413)
        optimized, after, quality, fallback = original, before, 'PASS', 'NONE'
        reason, strategy, transform_ms, candidate = Code.ROLLBACK.value, 'NO_OP', 0.0, None
        count_calls = 1
        quality_failure = False
        if not bypass and self.controls.check()['optimization_enabled']:
            projected = f.distinct(original)
            native_projected = f.native(f.render(projected))
            cancel_worker=Event()
            outcome = await self.observe(asyncio.to_thread(self.supervisor.call,
                PluginSpec(module='siriusx_beta.worker', function='transform'),
                {'case': case, 'nonce': nonce, 'before_tokens': before,
                 'config': asdict(self.config)},cancelled=cancel_worker),disconnected,cancel_worker=cancel_worker)
            if not outcome.success:
                reason, quality = Code.OPTIMIZER.value, 'UNKNOWN'
                fallback = self.raw_fallback(original, reason)
            else:
                value = outcome.value
                if type(value) is dict and value.get('reason') == Code.EVALUATOR.value:
                    reason, quality = Code.EVALUATOR.value, 'UNKNOWN'
                    fallback = self.raw_fallback(original, reason)
                elif (type(value) is not dict or value.get('quality') != 'PASS'
                        or value.get('removed_indices') != sorted(removable)
                        or value.get('native_count_binding_required') is not True or not value.get('post_execution_repriced')):
                    reason, quality = Code.QUALITY.value, 'FAIL'
                    fallback = self.raw_fallback(original, reason)
                    self.controls.set(optimization_enabled=False)
                    quality_failure = True
                else:
                    transform_ms = value['transform_ms']
                    # No transformed representation is sent even to the native
                    # token counter until the full deterministic gate passes.
                    after_projection = await self.dispatch(request_id, self.config.money('count_reservation_usd'),
                        lambda: self.provider.count(native_projected, key),client_id=client_id,case=case,disconnected=disconnected)
                    count_calls += 1
                    if after_projection > before:
                        self.controls.set(shutdown=True)
                        raise BetaError(Code.ACCOUNTING, 502)
                    # Full local preparation and token-preflight latency is an
                    # added overhead, not just the fast dedup inner loop.
                    added_ms = (perf_counter() - started) * 1000
                    candidate = quote(self.config, before, after_projection, added_ms)
                    reason = candidate.reason
                    if candidate.accepted and self.controls.check()['optimization_enabled']:
                        optimized, after, strategy = projected, after_projection, 'DEDUPLICATE'
        # A rollback completed while the worker/preflights ran takes priority.
        if not self.controls.check(require_live=True)['optimization_enabled']:
            optimized, after, strategy = original, before, 'NO_OP'
            if reason not in {Code.QUALITY.value, Code.EVALUATOR.value, Code.OPTIMIZER.value}:
                reason = Code.ROLLBACK.value
        if await disconnected():
            raise BetaError(Code.CLIENT_DISCONNECTED, 499)
        # Reserve the ORIGINAL upper bound so an immediate rollback can safely
        # choose the original without an unreserved cost increase or retry.
        generation_reserve = (Decimal(before) * self.config.money('input_usd_per_million')
            + self.config.maximum_output_tokens * self.config.money('output_usd_per_million')) / 1000000
        async def generation():
            nonlocal optimized, after, strategy, reason, candidate
            if not self.controls.check(require_live=True)['optimization_enabled']:
                optimized, after, strategy = original, before, 'NO_OP'
                if reason not in {Code.QUALITY.value, Code.EVALUATOR.value, Code.OPTIMIZER.value}:
                    reason = Code.ROLLBACK.value
            if strategy == 'DEDUPLICATE':
                # Include reservation fsync and every preparation step, then
                # recheck the actual projected body's price just before IO.
                candidate = quote(self.config,before,after,(perf_counter()-started)*1000)
                if not candidate.accepted:
                    optimized,after,strategy,reason=original,before,'NO_OP',candidate.reason
            return await self.provider.generate(native_projected if strategy == 'DEDUPLICATE' else native_original,key,stream)
        text, counts, model, ttft, provider_ms = await self.dispatch(request_id, generation_reserve,
            generation,client_id=client_id,case=case,disconnected=disconnected)
        if (counts['promptTokenCount'] != after or counts['candidatesTokenCount'] + (counts['thoughtsTokenCount'] or 0)
                > self.config.maximum_output_tokens or not f.output_quality(text)):
            self.controls.set(shutdown=True)
            raise BetaError(Code.ACCOUNTING if counts['promptTokenCount'] != after else Code.QUALITY, 502)
        elapsed = (perf_counter() - started) * 1000
        added = max(0.0, elapsed - provider_ms)
        final = quote(self.config, before, after, added)
        if strategy == 'DEDUPLICATE' and not final.accepted:
            # Too late to unsend; stop the beta and record the divergence rather
            # than issue a second billable request or claim a successful saving.
            self.controls.set(shutdown=True)
            raise BetaError(Code.ACCOUNTING, 502)
        actual_counts_reserve = count_calls * self.config.money('count_reservation_usd')
        net_zero = Decimal(final.modelled_net_zero_latency_usd)
        net = Decimal(final.modelled_net_lower_usd)
        gross, baseline = final.provider_gross_lower_usd, final.baseline_lower_usd
        if strategy == 'NO_OP':
            # Identical original forwarding saves zero provider dollars. All
            # optimizer/preflight overhead still counts as negative value.
            baseline, gross = final.optimized_upper_usd, '0'
            net_zero = -Decimal(final.execution_usd) - actual_counts_reserve
            net = net_zero - Decimal(final.latency_penalty_usd)
        value = record(request_id, client_id, strategy=strategy, reason_code=reason,
            input_tokens_before=before, input_tokens_after=after, duplicate_tokens_removed=before-after,
            duplicate_ratio=candidate.duplicate_ratio if candidate else None, provider_cost_before=baseline,
            provider_cost_after=final.optimized_upper_usd, provider_gross_saving=gross,
            execution_cost=final.execution_usd, diagnostic_count_reservations=str(actual_counts_reserve),
            modelled_net_saving=str(net), modelled_net_saving_zero_latency=str(net_zero),
            modelled_saving_percent=str(net / Decimal(baseline) * 100) if Decimal(baseline) else '0',
            candidate_net_saving=candidate.modelled_net_lower_usd if candidate else None,
            transform_latency_ms=transform_ms, added_latency_ms=added, provider_ttft_ms=ttft,
            total_latency_ms=elapsed, quality_status=quality, fallback_action=fallback,
            cached_input_tokens=counts['cachedContentTokenCount'], completion_tokens=counts['candidatesTokenCount'],
            reasoning_tokens=counts['thoughtsTokenCount'], total_tokens=counts['totalTokenCount'])
        self.journal.write(value)
        if quality_failure:
            self.controls.set(shutdown=True)
        return text, counts, model


def create_app(service):
    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await service.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(BetaError)
    async def fixed_error(request, error):
        return JSONResponse({'error': {'code': error.code.value}}, status_code=error.status,
            headers={'cache-control': 'no-store'})

    @app.get('/health/ready')
    async def ready():
        service.controls.check()
        return {'version': '0.1.0-beta.1', 'live_approved': service.controls.read()['live_approved'],
                'workloads': 'PUBLIC_SYNTHETIC_ONLY'}

    @app.get('/beta/metadata')
    async def metadata(request: Request):
        client, _ = service.authorize(request)
        return JSONResponse({'mode': 'PRIVATE_BETA_METADATA_NOT_INVOICE',
            'records': [v for v in service.journal.records() if v['client_id'] == client],
            'spend': service.ledger.snapshot()}, headers={'cache-control': 'no-store'})

    @app.get('/')
    async def dashboard():
        return FileResponse(Path(__file__).resolve().parent.parent / 'beta_dashboard/index.html',
            headers={'cache-control': 'no-store', 'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'", 'x-content-type-options': 'nosniff'})

    @app.get('/beta-static/{name}')
    async def static(name: str):
        if name not in {'app.mjs', 'metrics.mjs', 'styles.css'}:
            raise BetaError(Code.INVALID_REQUEST, 404)
        return FileResponse(Path(__file__).resolve().parent.parent / 'beta_dashboard' / name,
            media_type='text/javascript' if name.endswith('mjs') else 'text/css', headers={'cache-control': 'no-store'})

    @app.post('/v1/chat/completions')
    async def completion(request: Request):
        request_started = perf_counter()
        client, allowed = service.authorize(request)
        request_id = str(uuid4())
        try:
            service.controls.check()
            async with service.admission.enter(client):
                body = bytearray()
                try:
                    async with asyncio.timeout(service.config.pending_timeout_seconds):
                        async for chunk in request.stream():
                            body.extend(chunk)
                            if len(body) > service.config.maximum_body_bytes:
                                raise BetaError(Code.INVALID_REQUEST, 413)
                except TimeoutError:
                    raise BetaError(Code.CAPACITY, 503) from None
                try:
                    def pairs(items):
                        result = {}
                        for key, item in items:
                            if key in result:
                                raise ValueError
                            result[key] = item
                        return result
                    value = json.loads(body, object_pairs_hook=pairs)
                    if (type(value) is not dict or set(value) != {'case', 'stream'} or type(value['case']) is not str
                            or type(value['stream']) is not bool):
                        raise ValueError
                except Exception:
                    raise BetaError(Code.INVALID_REQUEST, 400) from None
                if value['case'] not in allowed:
                    raise BetaError(Code.WORKLOAD_FORBIDDEN, 403)
                if len(request.headers.getlist('x-siriusx-bypass')) > 1 or request.headers.get('x-siriusx-bypass', 'false') not in {'true', 'false'}:
                    raise BetaError(Code.INVALID_REQUEST, 400)
                # Concurrency is one by default. Client identity is passed as
                # metadata, never derived from prompt text.
                text, counts, model = await service.run(request_id, client, value['case'], value['stream'],
                    request.headers.get('x-siriusx-bypass') == 'true', request.is_disconnected,
                    request_started=request_started)
                if value['stream']:
                    async def chunks():
                        # Bounded full-response quality gate; no content leaves
                        # before synthetic output validation. Native parser has
                        # already preserved every UTF-8/SSE fragment.
                        event = {'id': request_id, 'model': model, 'choices': [{'index': 0,
                            'delta': {'content': text}, 'finish_reason': 'stop'}], 'usage': counts}
                        yield b'data: ' + p.encode(event) + b'\n\ndata: [DONE]\n\n'
                    return StreamingResponse(chunks(), media_type='text/event-stream', headers={'cache-control': 'no-store'})
                return JSONResponse({'id': request_id, 'model': model, 'choices': [{'index': 0,
                    'message': {'role': 'assistant', 'content': text}, 'finish_reason': 'stop'}], 'usage': counts},
                    headers={'cache-control': 'no-store'})
        except asyncio.CancelledError:
            raise
        except BetaError as error:
            if error.code in {Code.TIMEOUT, Code.UPSTREAM, Code.ACCOUNTING, Code.QUALITY}:
                service.controls.set(shutdown=True)
            service.journal.write(record(request_id, client, strategy='STOP', reason_code=error.code.value,
                status='BLOCKED' if error.status < 500 else 'FAILED', fallback_action='STOP', error_category=error.code.value))
            raise
        except Exception:
            # Unknown faults are never an authorization to dispatch any body.
            service.controls.set(shutdown=True)
            service.journal.write(record(request_id, client, strategy='STOP', reason_code=Code.INTERNAL.value,
                status='FAILED', fallback_action='STOP', error_category=Code.INTERNAL.value))
            raise BetaError(Code.INTERNAL, 500) from None
    return app
