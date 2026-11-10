"""Isolated staging auth adapter for only this manifest's synthetic bodies."""
# ruff: noqa: BLE001 -- Startup errors must remain fixed and content-free.
import json
import logging
import os
from time import perf_counter

import dedup_corpus as f
import gemini_observer as original_observer
import gemini_protocol as p
import httpx
from experiment import ROOT


def native_request(request):
    probe = original_observer.CURRENT.get()
    if probe is None or str(request.url) != p.GENERATE or request.method != 'POST':
        raise p.Stop('PROVIDER_ROUTE_FORBIDDEN')
    manifest = json.loads((ROOT / 'run/manifest.json').read_text())
    body = request.content
    native = f.allowed_body(body, manifest)
    auth = request.headers.pop('authorization', '')
    if not auth.startswith('Bearer ') or not auth[7:] or not auth[7:].isascii() or any(c.isspace() for c in auth[7:]):
        raise p.Stop('HARNESS_FAILED')
    headers = dict(request.headers)
    headers['x-goog-api-key'] = auth[7:]
    headers['content-length'] = str(len(native))
    mapped = httpx.Request('POST', p.STREAM, content=native, headers=headers, extensions=request.extensions)
    probe['transient_request'] = mapped
    probe['chat_body'], probe['native_body'] = p.metadata(body), p.metadata(native)
    probe['endpoint'] = 'STREAM_GENERATE_CONTENT'
    probe['adapter_prepare_latency_ms'] = (perf_counter() - probe['started']) * 1000
    return mapped


class Auth(httpx.Auth):
    requires_request_body = True

    def auth_flow(self, request):
        mapped = native_request(request)
        try:
            yield mapped
        finally:
            mapped.headers.pop('x-goog-api-key', None)


def client(*args, **kwargs):
    hooks = {k: list(v) for k, v in kwargs.get('event_hooks', {}).items()}
    hooks.setdefault('response', []).append(original_observer.response_hook)
    kwargs['event_hooks'], kwargs['auth'] = hooks, Auth()
    return original_observer.CLIENT(*args, **kwargs)


def main():
    logging.disable(logging.CRITICAL)
    try:
        import uvicorn
        from siriusx_optimizer.runtime import create_runtime_app
        os.environ['SIRIUSX_REGISTRY_PATH'] = str(ROOT / 'registry.json')
        httpx.AsyncClient = client
        uvicorn.run(original_observer.Observer(create_runtime_app()), host='0.0.0.0', port=8080,
                    access_log=False, log_config=None)
    except Exception:
        raise SystemExit('DEDUP_OBSERVER_STARTUP_FAILED') from None


if __name__ == '__main__':
    main()
