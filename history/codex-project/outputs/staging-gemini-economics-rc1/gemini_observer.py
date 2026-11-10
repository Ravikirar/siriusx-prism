"""Staging-only native Gemini boundary; frozen RC1 methods remain unchanged."""
# ruff: noqa: BLE001 -- Payload-bearing startup errors are never exposed.
import json
import logging
from contextvars import ContextVar
from time import perf_counter

import gemini_protocol as p
import httpx

CURRENT = ContextVar('gemini_probe', default=None)
CLIENT = httpx.AsyncClient


def native_request(request):
    probe = CURRENT.get()
    if probe is None:
        raise p.Stop('PARITY_FAIL')
    # Reject unknown bodies/routes BEFORE network I/O or hashing any content.
    if str(request.url) != p.GENERATE or request.method != 'POST':
        raise p.Stop('PROVIDER_ROUTE_FORBIDDEN')
    body = request.content
    native = p.native_for_chat(body)
    auth = request.headers.pop('authorization', '')
    if not auth.startswith('Bearer ') or not auth[7:] or not auth[7:].isascii() or any(c.isspace() for c in auth[7:]):
        raise p.Stop('HARNESS_FAILED')
    headers = dict(request.headers)
    headers['x-goog-api-key'] = auth[7:]
    headers['content-length'] = str(len(native))
    # Yield a new native request through httpx's supported auth-flow interface.
    # No sealed RC1 method or private httpx cache is replaced.
    mapped = httpx.Request('POST', p.STREAM if json.loads(body)['stream'] else p.GENERATE,
        content=native, headers=headers, extensions=request.extensions)
    probe['transient_request'] = mapped
    probe['chat_body'] = p.metadata(body)
    probe['native_body'] = p.metadata(native)
    probe['endpoint'] = 'STREAM_GENERATE_CONTENT' if json.loads(body)['stream'] else 'GENERATE_CONTENT'
    probe['adapter_prepare_latency_ms'] = (perf_counter() - probe['started']) * 1000
    auth, body, native = None, None, None
    return mapped


class NativeAuth(httpx.Auth):
    requires_request_body = True

    def auth_flow(self, request):
        mapped = native_request(request)
        try:
            yield mapped
        finally:
            mapped.headers.pop('x-goog-api-key', None)


async def response_hook(response):
    # The frozen exchanger normally clears authorization. This native adapter
    # adds a different header, so clear it as soon as response headers arrive.
    response.request.headers.pop('x-goog-api-key', None)


def client(*args, **kwargs):
    hooks = {k: list(v) for k, v in kwargs.get('event_hooks', {}).items()}
    hooks.setdefault('response', []).append(response_hook)
    kwargs['event_hooks'] = hooks
    kwargs['auth'] = NativeAuth()
    return CLIENT(*args, **kwargs)


class Observer:
    def __init__(self, app):
        self.app, self.latest = app, None

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['path'] == '/__gemini_probe':
            body = p.encode(self.latest)
            await send({'type': 'http.response.start', 'status': 200, 'headers': [
                (b'content-type', b'application/json'), (b'cache-control', b'no-store')]})
            await send({'type': 'http.response.body', 'body': body})
            return
        if scope['type'] != 'http' or scope.get('method') != 'POST':
            return await self.app(scope, receive, send)
        value = {'chat_body': None, 'native_body': None, 'endpoint': None,
            'adapter_prepare_latency_ms': None, 'started': perf_counter()}
        token = CURRENT.set(value)
        try:
            await self.app(scope, receive, send)
        finally:
            outbound = value.pop('transient_request', None)
            if outbound is not None:
                outbound.headers.pop('x-goog-api-key', None)
            value.pop('started', None)
            self.latest = value
            CURRENT.reset(token)


def main():
    logging.disable(logging.CRITICAL)
    try:
        import uvicorn
        from siriusx_optimizer.runtime import create_runtime_app
        httpx.AsyncClient = client
        uvicorn.run(Observer(create_runtime_app()), host='0.0.0.0', port=8080, access_log=False, log_config=None)
    except Exception:
        raise SystemExit('GEMINI_OBSERVER_STARTUP_FAILED') from None


if __name__ == '__main__':
    main()
