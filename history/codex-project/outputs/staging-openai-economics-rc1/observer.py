"""External synthetic-body/request-ID observation around unchanged frozen RC1."""
# ruff: noqa: BLE001 -- Fixed startup errors never include configuration/payloads.
import json
import logging
import re
from contextvars import ContextVar
from time import perf_counter

import httpx
from calibration import body_metadata, known_bodies

CURRENT = ContextVar('economic_probe', default=None)
CLIENT = httpx.AsyncClient


async def request_hook(request):
    probe = CURRENT.get()
    if probe is None:
        return
    # This observer is synthetic-only. Refuse unknown raw bodies BEFORE upstream I/O.
    allowed = known_bodies()
    if request.content not in allowed or request.url != 'https://api.openai.com/v1/chat/completions':
        raise ValueError('SYNTHETIC_BODY_REQUIRED')
    probe['outbound'] = body_metadata(request.content)
    probe['gateway_prepare_latency_ms'] = (perf_counter() - probe['started']) * 1000


async def response_hook(response):
    probe = CURRENT.get()
    if probe is not None:
        value = response.headers.get('x-request-id')
        probe['provider_request_id'] = value if type(value) is str and re.fullmatch('req_[A-Za-z0-9_-]{1,120}', value) else None


def client(*args, **kwargs):
    hooks = {k: list(v) for k, v in kwargs.get('event_hooks', {}).items()}
    hooks.setdefault('request', []).append(request_hook)
    hooks.setdefault('response', []).append(response_hook)
    kwargs['event_hooks'] = hooks
    return CLIENT(*args, **kwargs)


class Observer:
    def __init__(self, app):
        self.app, self.latest = app, {'outbound': None, 'provider_request_id': None, 'gateway_prepare_latency_ms': None}

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['path'] == '/__economic_probe':
            body = json.dumps(self.latest, allow_nan=False).encode()
            await send({'type': 'http.response.start', 'status': 200, 'headers': [
                (b'content-type', b'application/json'), (b'cache-control', b'no-store')]})
            await send({'type': 'http.response.body', 'body': body})
            return
        if scope['type'] != 'http' or scope.get('method') != 'POST':
            return await self.app(scope, receive, send)
        value = {'outbound': None, 'provider_request_id': None, 'gateway_prepare_latency_ms': None, 'started': perf_counter()}
        token = CURRENT.set(value)
        try:
            await self.app(scope, receive, send)  # Native policy, preparation and opaque byte relay.
        finally:
            value.pop('started', None)
            self.latest = value
            CURRENT.reset(token)


def main():
    logging.disable(logging.CRITICAL)
    try:
        import uvicorn
        from siriusx_optimizer.runtime import create_runtime_app
        httpx.AsyncClient = client  # External factory hooks; no shipped method/timeout replacement.
        application = Observer(create_runtime_app())
        uvicorn.run(application, host='0.0.0.0', port=8080, access_log=False, log_config=None)
    except Exception:
        raise SystemExit('ECONOMIC_OBSERVER_STARTUP_FAILED') from None


if __name__ == '__main__':
    main()
