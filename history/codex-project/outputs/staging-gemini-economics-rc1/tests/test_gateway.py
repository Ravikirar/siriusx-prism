"""Actual frozen RC1 gateway and external Gemini boundary; upstream mocked."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gemini_observer as observer
import gemini_protocol as p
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
from test_gemini import KEY, SECRET, Chunks, fixture, prices, wire


class FrozenGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, *, stream=False, privacy=PrivacyStatus.ALLOWED, allowed=True, mode='PASS'):
        pricing, capabilities = prices()
        registry = ProviderRegistry()
        registry.register(pricing, capabilities)
        routes = (ProviderRoute(provider='GEMINI', model=p.MODEL, endpoint=p.GENERATE),)
        security = SecurityPolicy(privacy_status=privacy, allowed_routes=frozenset({('GEMINI', p.MODEL)} if allowed else set()))
        pipeline = GatewayPipeline(GatewayProviders(registry, routes), security, default_policy(), plugin_warm_workers=2)
        calls, ephemeral = [], []
        async def handler(request):
            self.assertEqual(request.headers.get('x-goog-api-key'), KEY)
            self.assertNotIn('authorization', request.headers)
            ephemeral.append(request)
            calls.append({'native_body': p.metadata(request.content), 'endpoint': str(request.url)})
            if mode == 'TIMEOUT':
                raise httpx.ReadTimeout(SECRET, request=request)
            if stream:
                raw = wire()
                return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=Chunks([raw[:17], raw[17:]]))
            return httpx.Response(200, headers={'content-type': 'application/json'}, json=fixture())
        app = observer.Observer(create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(handler))))
        body = p.encode(p.payload(stream))
        if mode == 'UNKNOWN_BODY':
            body = body.replace(b'Fictional item 000', SECRET.encode())
        try:
            with patch.object(httpx, 'AsyncClient', observer.client):
                async with observer.CLIENT(transport=httpx.ASGITransport(app=app), base_url='http://local') as client:
                    reply = await client.post('/v1/chat/completions', content=body, headers={
                        'authorization': 'Bearer ' + KEY, 'content-type': 'application/json'})
            self.assertNotIn(KEY, reply.text)
            self.assertNotIn(SECRET, reply.text)
            self.assertNotIn('transient_request', app.latest)
            self.assertNotIn('started', app.latest)
            for request in ephemeral:
                self.assertNotIn('x-goog-api-key', request.headers)
                self.assertNotIn('authorization', request.headers)
            return reply, calls, app.latest, body
        finally:
            pipeline.shutdown_plugins()

    async def test_noop_native_body_and_semantic_parity(self):
        reply, calls, probe, body = await self.exercise()
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(calls, [{'native_body': p.metadata(p.native_for_chat(body)), 'endpoint': p.GENERATE}])
        self.assertEqual(probe['chat_body'], p.metadata(body))
        self.assertEqual(probe['native_body'], p.metadata(p.native_for_chat(body)))
        self.assertEqual(reply.json(), fixture())

    async def test_frozen_stream_relay_keeps_exact_native_sse_bytes(self):
        reply, calls, probe, body = await self.exercise(stream=True)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.content, wire())
        self.assertEqual(calls, [{'native_body': p.metadata(p.native_for_chat(body)), 'endpoint': p.STREAM}])
        self.assertEqual(probe['endpoint'], 'STREAM_GENERATE_CONTENT')
        parser = p.SSE()
        parser.feed(reply.content)
        parser.finish()
        self.assertEqual(parser.text, p.EXPECTED)

    async def test_privacy_block_never_calls_provider_or_native_adapter(self):
        reply, calls, probe, _ = await self.exercise(privacy=PrivacyStatus.BLOCKED)
        self.assertEqual(reply.status_code, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_forbidden_route_never_calls_provider(self):
        reply, calls, probe, _ = await self.exercise(allowed=False)
        self.assertEqual(reply.status_code, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_unknown_customer_body_cannot_dispatch_or_be_fingerprinted(self):
        reply, calls, probe, _ = await self.exercise(mode='UNKNOWN_BODY')
        self.assertEqual(reply.status_code, 502)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_upstream_timeout_is_fixed_error_and_clears_native_key(self):
        reply, calls, _, _ = await self.exercise(mode='TIMEOUT')
        self.assertEqual(reply.status_code, 504)
        self.assertEqual(len(calls), 1)
        self.assertEqual(reply.json()['error']['code'], 'UPSTREAM_TIMEOUT')
