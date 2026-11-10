"""Actual frozen gateway, native synthetic adapter, mocked upstream only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dedup_corpus as f
import experiment as e
import gemini_observer as old
import gemini_protocol as p
import httpx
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
from test_experiment import KEY, SECRET, Chunks, generation, manifest


class FrozenGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, privacy=PrivacyStatus.ALLOWED, allowed=True, mode='PASS'):
        pricing, caps = e.services()
        registry = ProviderRegistry()
        registry.register(pricing, caps)
        pipeline = GatewayPipeline(GatewayProviders(registry, (ProviderRoute(provider='GEMINI', model=p.MODEL, endpoint=p.GENERATE),)),
            SecurityPolicy(privacy_status=privacy, allowed_routes=frozenset({('GEMINI', p.MODEL)} if allowed else set())),
            default_policy(), plugin_warm_workers=2)
        values, requests = [], []
        m = manifest()
        request, _ = f.fixture('SMALL_10', m['nonces']['SMALL_10'])
        chat = p.encode(f.render(f.distinct(request)))
        async def handler(request):
            self.assertEqual(request.headers.get('x-goog-api-key'), KEY)
            self.assertNotIn('authorization', request.headers)
            requests.append(request)
            values.append(p.metadata(request.content))
            if mode == 'TIMEOUT':
                raise httpx.ReadTimeout(SECRET, request=request)
            wire = b'data: ' + p.encode(generation(4000)) + b'\n\n'
            return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=Chunks(wire))
        app = old.Observer(create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(handler))))
        if mode == 'UNKNOWN':
            chat = chat.replace(b'Atlas', SECRET.encode())
        try:
            with tempfile.TemporaryDirectory() as folder:
                (Path(folder) / 'run').mkdir()
                (Path(folder) / 'run/manifest.json').write_text(json.dumps(m))
                with patch.object(observer, 'ROOT', Path(folder)), patch.object(httpx, 'AsyncClient', observer.client):
                    async with old.CLIENT(transport=httpx.ASGITransport(app=app), base_url='http://local') as client:
                        reply = await client.post('/v1/chat/completions', content=chat,
                            headers={'authorization': 'Bearer ' + KEY, 'content-type': 'application/json'})
            self.assertNotIn(KEY, reply.text)
            self.assertNotIn(SECRET, reply.text)
            self.assertNotIn('transient_request', app.latest)
            for request in requests:
                self.assertNotIn('x-goog-api-key', request.headers)
            return reply, values, app.latest, chat
        finally:
            pipeline.shutdown_plugins()

    async def test_native_stream_tools_schema_and_unicode_body_parity(self):
        reply, calls, probe, body = await self.exercise()
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(calls, [p.metadata(f.allowed_body(body, manifest()))])
        self.assertEqual(probe['native_body'], calls[0])
        parser = p.SSE()
        parser.feed(reply.content)
        parser.finish()
        self.assertTrue(f.output_quality(parser.text))

    async def test_privacy_block_never_dispatches(self):
        reply, calls, probe, _ = await self.exercise(privacy=PrivacyStatus.BLOCKED)
        self.assertEqual(reply.status_code, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_forbidden_route_never_dispatches(self):
        reply, calls, probe, _ = await self.exercise(allowed=False)
        self.assertEqual(reply.status_code, 403)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_unknown_customer_body_not_forwarded_or_hashed(self):
        reply, calls, probe, _ = await self.exercise(mode='UNKNOWN')
        self.assertEqual(reply.status_code, 502)
        self.assertFalse(calls)
        self.assertIsNone(probe['native_body'])

    async def test_native_timeout_cleans_key_and_fixed_error(self):
        reply, calls, _, _ = await self.exercise(mode='TIMEOUT')
        self.assertEqual(reply.status_code, 504)
        self.assertEqual(len(calls), 1)
        self.assertEqual(reply.json()['error']['code'], 'UPSTREAM_TIMEOUT')


if __name__ == '__main__':
    unittest.main()
