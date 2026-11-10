"""Real frozen orchestration, mocked upstream; no network or paid API calls."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calibration as c
import observer
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.enums import PrivacyStatus
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import (
    GatewayProviders,
    ProviderHTTP,
    ProviderRoute,
)
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.provider_registry import ProviderRegistry
from test_calibration import KEY, SECRET, Chunks, response, wire
from test_deterministic_adapter import prices


class NativeGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, *, stream=False, privacy=PrivacyStatus.ALLOWED, allowed=True):
        pricing, capabilities = prices()
        registry = ProviderRegistry()
        registry.register(pricing, capabilities)
        routes = (ProviderRoute(provider='OPENAI', model=c.MODEL, endpoint=c.ENDPOINT),)
        security = SecurityPolicy(privacy_status=privacy, allowed_routes=frozenset({('OPENAI', c.MODEL)} if allowed else set()))
        pipeline = GatewayPipeline(GatewayProviders(registry, routes), security, default_policy(), plugin_warm_workers=2)
        calls = []
        async def handler(request):
            calls.append(c.body_metadata(request.content))
            if stream:
                raw = wire()
                return httpx.Response(200, headers={'x-request-id': 'req_TEST_123', 'content-type': 'text/event-stream'}, stream=Chunks([raw[:17], raw[17:]]))
            return httpx.Response(200, headers={'x-request-id': 'req_TEST_123', 'content-type': 'application/json'}, json=response())
        app = observer.Observer(create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(handler))))
        body = json.dumps(c.payload(stream), ensure_ascii=False, separators=(',', ':')).encode()
        try:
            # Observe external I/O only; do not alter sealed pipeline/provider methods.
            with patch.object(httpx, 'AsyncClient', observer.client):
                async with observer.CLIENT(transport=httpx.ASGITransport(app=app), base_url='http://local') as client:
                    reply = await client.post('/v1/chat/completions', content=body, headers={
                        'authorization': 'Bearer ' + KEY, 'content-type': 'application/json'})
                    if reply.status_code == 200 and stream:
                        parser = c.SSE()
                        parser.feed(reply.content)
                        parser.finish()
                        self.assertEqual(parser.content, 'READY')
                    self.assertNotIn(KEY, reply.text)
                    self.assertNotIn(SECRET, reply.text)
            return reply.status_code, calls, app.latest, body
        finally:
            pipeline.shutdown_plugins()

    async def test_exact_native_noop_nonstream_body_and_request_id(self):
        status, calls, probe, body = await self.exercise()
        self.assertEqual(status, 200)
        self.assertEqual(calls, [c.body_metadata(body)])
        self.assertEqual(probe['outbound'], c.body_metadata(body))
        self.assertEqual(probe['provider_request_id'], 'req_TEST_123')
        self.assertNotIn('started', probe)

    async def test_exact_native_stream_bytes_and_body(self):
        status, calls, probe, body = await self.exercise(stream=True)
        self.assertEqual(status, 200)
        self.assertEqual(calls, [c.body_metadata(body)])
        self.assertEqual(probe['outbound'], c.body_metadata(body))

    async def test_native_privacy_block_never_dispatches(self):
        status, calls, probe, _ = await self.exercise(privacy=PrivacyStatus.BLOCKED)
        self.assertEqual(status, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['outbound'])

    async def test_native_forbidden_route_never_dispatches(self):
        status, calls, probe, _ = await self.exercise(allowed=False)
        self.assertEqual(status, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['outbound'])
