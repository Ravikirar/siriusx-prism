"""Free invited-user API. Request and response content never enter persistent state."""
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import siriusx_beta5
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7.native_protocol import encode
from siriusx_beta4.ops import event

from .adapter import MAX_OWNER_BODY_BYTES, validate

DASHBOARD = Path(siriusx_beta5.__file__).resolve().parent / 'dashboard'

MESSAGES = {
    Code.UPSTREAM: 'AI provider is temporarily unavailable.',
    Code.TIMEOUT: 'AI provider is temporarily unavailable.',
    Code.PRIVACY: 'Request blocked by safety or routing policy.',
    Code.ROUTE: 'Request blocked by safety or routing policy.',
}


def _unique_pairs(items):
    result = {}
    for key, item in items:
        if key in result:
            raise ValueError
        result[key] = item
    return result


def create_app(service):
    @asynccontextmanager
    async def lifespan(_app):
        try:
            if hasattr(service.supervisor, 'startup'):
                try:
                    await asyncio.to_thread(service.supervisor.startup, warm_workers=1, timeout_seconds=15)
                except Exception:  # noqa: BLE001 - capacity failure leads to NO_OP
                    service.worker_start_failed = True
            yield
        finally:
            await service.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(BetaError)
    async def fixed_error(_request, error):
        return JSONResponse({'error': {'code': error.code.value,
            'message': MESSAGES.get(error.code, 'Request could not be completed.')}}, status_code=error.status,
            headers={'cache-control': 'no-store'})

    @app.get('/health/ready')
    async def health():
        flags = service.controls.read()
        return {'version': '0.1.0-beta.6', 'provider': 'INCEPTION', 'model': service.model,
            'live_approved': flags['live_approved'], 'shutdown': flags['shutdown'],
            'private_beta': True, 'billing': 'FREE_TESTING'}

    @app.get('/beta/metadata')
    async def metadata(request: Request):
        client, _ = service.authorize(request)
        service.controls.check()
        if client not in service.allowed_clients:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        rows = [row for row in service.journal.records() if row['client_id'] == client]
        records = [{'timestamp_bucket': row['timestamp_bucket'],
            'strategy': row['strategy'],
            'tokens_before': row['original_tokens'] if row['token_count_source'] == 'PROVIDER_USAGE' else None,
            'tokens_after': row['forwarded_tokens'] if row['token_count_source'] == 'PROVIDER_USAGE' else None,
            'tokens_saved': 0 if row['token_count_source'] == 'PROVIDER_USAGE' else None,
            'estimated_provider_saving_usd': row['gross_saving_usd'],
            'optimization_latency_ms': row['optimization_ms']} for row in rows]
        return JSONResponse({'mode': 'PRIVATE_BETA_FREE_TESTING',
            'requests': len(records), 'records': records},
            headers={'cache-control': 'no-store'})

    @app.get('/beta/admin/metadata')
    async def admin_metadata(request: Request):
        service.authorize_admin(request)
        return JSONResponse({'mode': 'OWNER_ONLY_FREE_BETA',
            'metrics': service.admin_metadata()}, headers={'cache-control': 'no-store'})

    @app.get('/beta/admin')
    async def admin_panel():
        path = DASHBOARD / 'admin.html'
        return FileResponse(path, headers={'cache-control': 'no-store',
            'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'",
            'x-content-type-options': 'nosniff'})

    @app.get('/')
    async def dashboard():
        path = DASHBOARD / 'index.html'
        return FileResponse(path, headers={'cache-control': 'no-store',
            'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'",
            'x-content-type-options': 'nosniff'})

    @app.get('/beta-static/{name}')
    async def static(name: str):
        if name not in {'app.mjs', 'admin.mjs', 'styles.css'}:
            raise BetaError(Code.INVALID_REQUEST, 404)
        path = DASHBOARD / name
        return FileResponse(path, media_type='text/javascript' if name.endswith('mjs') else 'text/css',
            headers={'cache-control': 'no-store'})

    @app.post('/v1/chat/completions')
    async def completion(request: Request):
        started = perf_counter()
        client, _ = service.authorize(request)
        request_id = str(uuid4())
        try:
            service._guard(client)
            async with service.admission.enter(client):
                body = bytearray()
                try:
                    async with asyncio.timeout(service.config.pending_timeout_seconds):
                        async for chunk in request.stream():
                            body.extend(chunk)
                            if len(body) > MAX_OWNER_BODY_BYTES:
                                raise BetaError(Code.INVALID_REQUEST, 413)
                except TimeoutError:
                    raise BetaError(Code.CAPACITY, 503) from None
                try:
                    value = validate(json.loads(body, object_pairs_hook=_unique_pairs))
                except BetaError:
                    raise
                except Exception:  # noqa: BLE001 - never reflect malformed input
                    raise BetaError(Code.INVALID_REQUEST, 400) from None
                bypass_values = request.headers.getlist('x-siriusx-bypass')
                if len(bypass_values) > 1 or (bypass_values and bypass_values[0] not in {'true', 'false'}):
                    raise BetaError(Code.INVALID_REQUEST, 400)
                text, usage, model, strategy = await service.run_owner(request_id, client, value,
                    bool(bypass_values and bypass_values[0] == 'true'), request.is_disconnected)
                rows = [row for row in service.journal.records() if row['request_id'] == request_id]
                if len(rows) != 1:
                    raise BetaError(Code.INTERNAL, 500)
                service.ops_journal.write(event(request_id, client, http_status=200,
                    reason_code=rows[0]['reason_code'], strategy=strategy,
                    latency_ms=(perf_counter()-started)*1000))
                response = {'id': request_id, 'model': model, 'strategy': strategy,
                    'optimization_message': ('Request optimized before sending.' if strategy == 'DEDUPLICATE'
                                              else 'Request sent normally — optimization was not beneficial.'),
                    'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': text},
                                 'finish_reason': 'stop'}], 'usage': usage}
                if value.get('stream', False):
                    async def events():
                        event = {'id': request_id, 'model': model, 'strategy': strategy,
                            'choices': [{'index': 0, 'delta': {'content': text}, 'finish_reason': 'stop'}],
                            'usage': usage}
                        yield b'data: ' + encode(event) + b'\n\ndata: [DONE]\n\n'
                    return StreamingResponse(events(), media_type='text/event-stream',
                        headers={'cache-control': 'no-store'})
                return JSONResponse(response, headers={'cache-control': 'no-store'})
        except asyncio.CancelledError:
            raise
        except BetaError as error:
            try:
                service.ops_journal.write(event(request_id, client, http_status=error.status,
                    reason_code=error.code.value, latency_ms=(perf_counter()-started)*1000))
            except Exception:  # noqa: BLE001 - metadata failure shuts down, never reflects data
                service.controls.set(shutdown=True)
                raise BetaError(Code.INTERNAL, 500) from None
            if error.code in {Code.ACCOUNTING, Code.QUALITY} or (
                    error.code in {Code.TIMEOUT, Code.UPSTREAM} and service.breaker.open):
                service.controls.set(shutdown=True)
            raise
        except Exception:  # noqa: BLE001 - unknown faults never forward content
            service.controls.set(shutdown=True)
            try:
                service.ops_journal.write(event(request_id, client, http_status=500,
                    reason_code=Code.INTERNAL.value, latency_ms=(perf_counter()-started)*1000))
            except Exception:  # noqa: BLE001 - retain fixed external error
                service.controls.set(shutdown=True)
            raise BetaError(Code.INTERNAL, 500) from None

    return app
