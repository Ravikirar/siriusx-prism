"""Private synthetic beta gateway. No arbitrary customer-content ingress."""
import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.plugins.models import PluginLimits
from siriusx_optimizer.plugins.supervisor import PluginSupervisor

from . import fixtures as f
from . import protocol as p
from .cache_applicability import GEMINI_RULES, CacheRequestMetadata, classify_cache
from .config import BetaConfig
from .controls import Admission, AuthStore, Controls, ParentLedgerGuard, SpendLedger
from .economics import quote
from .errors import BetaError, Code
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
        # Share the durable spend/auth/control state with beta.1 if deployed,
        # but keep version-specific metadata journals distinct.
        self.journal = MetadataJournal(self.directory / 'metadata-beta2.jsonl')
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
                try:
                    await asyncio.wait_for(stopped.wait(),.05)
                except TimeoutError:
                    pass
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

    async def run(self, request_id, client_id, case, stream, bypass, disconnected, *, request_started=None):
        # UNKNOWN remains a hard exclusion. No implicit-cache disable signal or
        # exact calibrated-model cache minimum is verified for this profile.
        # A nonce, absent cached usage, or client flag cannot change that fact.
        self.controls.check(require_live=True)
        if not self._provider_key:
            raise BetaError(Code.UPSTREAM,503)
        self.ledger.admit(request_id)
        started=request_started if request_started is not None else perf_counter()
        original,_=f.fixture(case,secrets.token_hex(16))
        flags=self.controls.check(require_live=True)
        pricing=ProviderPricing(provider='GEMINI',model=self.config.model,
            input_cost_per_million=float(self.config.input_usd_per_million),
            cached_input_cost_per_million=float(self.config.cached_input_usd_per_million),
            output_cost_per_million=float(self.config.output_usd_per_million))
        caps=ProviderCapabilities(provider='GEMINI',model=self.config.model,context_window=1048576,
            supports_tools=True,supports_streaming=True,supports_prompt_cache=True,
            supports_native_compaction=False,supports_vision=False,cache_minimum_tokens=0,
            cache_requires_exact_prefix=True)
        # Zero denotes an unspecified local estimate, never cache-ineligibility
        # evidence. All deduplication candidates are withheld under UNKNOWN.
        policy=replace(default_policy(),minimum_net_saving_usd=float(self.config.minimum_modelled_net_saving_usd),
            minimum_net_saving_percent=float(self.config.minimum_modelled_net_saving_percent),
            max_added_latency_ms=self.config.maximum_added_latency_ms,allow_context_pruning=False,
            allow_semantic_compression=False,allow_model_routing=False,allow_native_compaction=False)
        features=analyze_request(original,capabilities=caps,policy=policy,
            context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED if flags['privacy_allowed'] else PrivacyStatus.BLOCKED,
                                    original_route_allowed=flags['route_allowed'],estimated_output_tokens=512,
                                    user_bypass=bypass))
        # The pure frozen planner still decides; no raw text enters the planner.
        decision=plan_request(features,pricing,caps,policy,())
        expected_strategy=Strategy.RAW_FORWARD if bypass else Strategy.NO_OP
        if decision.selected_strategy is not expected_strategy:
            raise BetaError(Code.PRIVACY,403)
        reason=Code.ROLLBACK.value if bypass or not flags['optimization_enabled'] else Code.CACHE.value
        native=f.native(f.render(original))
        key=self._provider_key
        before=await self.dispatch(request_id,self.config.money('count_reservation_usd'),
            lambda:self.provider.count(native,key),client_id=client_id,case=case,disconnected=disconnected)
        if before>self.config.maximum_request_tokens:
            raise BetaError(Code.INVALID_REQUEST,413)
        cache_metadata=CacheRequestMetadata('GEMINI',self.config.model,GEMINI_RULES.service,
            input_tokens=before,exact_input_count=True,explicit_cache_attached='cachedContent' in native,
            reusable_prefix=features.stable_prefix_reusable)
        applicability=classify_cache(cache_metadata,GEMINI_RULES)
        reserve=(Decimal(before)*self.config.money('input_usd_per_million')+
                 self.config.maximum_output_tokens*self.config.money('output_usd_per_million'))/1000000
        text,counts,model,ttft,provider_ms=await self.dispatch(request_id,reserve,
            lambda:self.provider.generate(native,key,stream),client_id=client_id,case=case,disconnected=disconnected)
        if (counts['promptTokenCount']!=before or counts['candidatesTokenCount']+(counts['thoughtsTokenCount'] or 0)>
                self.config.maximum_output_tokens or not f.output_quality(text)):
            self.controls.set(shutdown=True)
            raise BetaError(Code.ACCOUNTING if counts['promptTokenCount']!=before else Code.QUALITY,502)
        elapsed=(perf_counter()-started)*1000
        # Observed benefit may be explained, but never makes a destructive
        # transform eligible. Absent/zero usage still cannot prove no cache.
        applicability=classify_cache(replace(cache_metadata,cached_input_tokens=counts['cachedContentTokenCount']),GEMINI_RULES)
        added=max(0.0,elapsed-provider_ms)
        # Accounting retains actual auxiliary waits. Local-only benchmark
        # spans are separate; no provider waits are hidden from net value.
        final=quote(self.config,before,before,added)
        diagnostic=self.config.money('count_reservation_usd')
        zero=-Decimal(final.execution_usd)-diagnostic
        net=zero-Decimal(final.latency_penalty_usd)
        baseline=final.optimized_upper_usd
        self.journal.write(record(request_id,client_id,strategy='NO_OP',reason_code=reason,
            input_tokens_before=before,input_tokens_after=before,duplicate_tokens_removed=0,
            duplicate_ratio=None,provider_cost_before=baseline,provider_cost_after=baseline,provider_gross_saving='0',
            execution_cost=final.execution_usd,diagnostic_count_reservations=str(diagnostic),
            modelled_net_saving=str(net),modelled_net_saving_zero_latency=str(zero),
            modelled_saving_percent=str(net/Decimal(baseline)*100),transform_latency_ms=0,
            added_latency_ms=added,provider_ttft_ms=ttft,total_latency_ms=elapsed,quality_status='PASS',
            fallback_action='NONE',cached_input_tokens=counts['cachedContentTokenCount'],
            completion_tokens=counts['candidatesTokenCount'],reasoning_tokens=counts['thoughtsTokenCount'],
            total_tokens=counts['totalTokenCount'],**applicability.metadata()))
        return text,counts,model


def create_app(service):
    dashboard_dir = Path(__file__).resolve().parent / 'beta_dashboard'
    if not dashboard_dir.is_dir():
        dashboard_dir = Path(__file__).resolve().parent.parent / 'beta_dashboard'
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
        return {'version': '0.1.0-beta.2', 'live_approved': service.controls.read()['live_approved'],
                'workloads': 'PUBLIC_SYNTHETIC_ONLY'}

    @app.get('/beta/metadata')
    async def metadata(request: Request):
        client, _ = service.authorize(request)
        return JSONResponse({'mode': 'PRIVATE_BETA_METADATA_NOT_INVOICE',
            'records': [v for v in service.journal.records() if v['client_id'] == client],
            'spend': service.ledger.snapshot()}, headers={'cache-control': 'no-store'})

    @app.get('/')
    async def dashboard():
        return FileResponse(dashboard_dir / 'index.html',
            headers={'cache-control': 'no-store', 'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'", 'x-content-type-options': 'nosniff'})

    @app.get('/beta-static/{name}')
    async def static(name: str):
        if name not in {'app.mjs', 'metrics.mjs', 'styles.css'}:
            raise BetaError(Code.INVALID_REQUEST, 404)
        return FileResponse(dashboard_dir / name,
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
                except Exception:  # noqa: BLE001 - suppress content-bearing failure details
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
            if error.code in {Code.ACCOUNTING, Code.QUALITY} or (
                error.code in {Code.TIMEOUT, Code.UPSTREAM}
                and (not getattr(service, 'manages_provider_failures', False)
                     or service.breaker.open)):
                service.controls.set(shutdown=True)
            service.journal.write(record(request_id, client, model=getattr(service, 'model', p.MODEL),
                strategy='STOP', reason_code=error.code.value,
                status='BLOCKED' if error.status < 500 else 'FAILED', fallback_action='STOP', error_category=error.code.value))
            raise
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            # Unknown faults are never an authorization to dispatch any body.
            service.controls.set(shutdown=True)
            service.journal.write(record(request_id, client, model=getattr(service, 'model', p.MODEL),
                strategy='STOP', reason_code=Code.INTERNAL.value,
                status='FAILED', fallback_action='STOP', error_category=Code.INTERNAL.value))
            raise BetaError(Code.INTERNAL, 500) from None
    return app
