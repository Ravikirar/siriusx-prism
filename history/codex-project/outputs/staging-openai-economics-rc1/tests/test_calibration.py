"""Synthetic fixtures only. Every price/usage below is TEST DATA, not live evidence."""
import contextlib
import io
import json
import random
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calibration as c
import observer

SECRET = 'TEST_SECRET_गुप्त_秘密_🌍'
KEY = 'sk-TEST_DATA_ONLY_KEY'
BASE = {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'}
httpx_client = httpx.AsyncClient


def response(content='READY', prompts=1500, cached=0, outputs=3):
    return {'model': c.MODEL, 'choices': [{'message': {'content': content}}],
            'usage': {'prompt_tokens': prompts, 'prompt_tokens_details': {'cached_tokens': cached},
                      'completion_tokens': outputs, 'total_tokens': prompts + outputs}}


def wire(content='READY', prompts=1500, cached=0, outputs=3):
    events = [{'model': c.MODEL, 'choices': [{'delta': {'content': ch}}], 'usage': None} for ch in content]
    events.append({'model': c.MODEL, 'choices': [], 'usage': response(prompts=prompts, cached=cached, outputs=outputs)['usage']})
    return b''.join(b'data: ' + json.dumps(e, ensure_ascii=False).encode() + b'\n\n' for e in events) + b'data: [DONE]\n\n'


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


class AccountingTests(unittest.TestCase):
    def test_tampered_nested_journal_is_rejected_without_secret_in_error(self):
        state = {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'repeatability': None}
        self.assertEqual(c.validate_state(state), state)
        for changed in (state | {'messages': [{'content': SECRET}]}, state | {'records': [{'api_key': SECRET}]},
                        state | {'status': SECRET}, state | {'repeatability': {'secret': SECRET}}):
            with self.assertRaises(c.Stop) as error:
                c.validate_state(changed)
            self.assertNotIn(SECRET, str(error.exception))

    def test_config_prices_match_registry_and_official_snapshot_is_configurable(self):
        config = c.config()
        self.assertEqual(config['model'], c.MODEL)
        self.assertIsNone(config['optimization_infrastructure_usd_per_second'])
        self.assertEqual(config['active_strategy'], 'NO_OP')

    def test_cache_subset_is_billed_once_test_data(self):
        config = c.config()
        expected = (Decimal(1000) * Decimal('.4') + Decimal(500) * Decimal('.1') + Decimal(3) * Decimal('1.6')) / 1000000
        self.assertEqual(c.cost(config, 1500, 500, 3), expected)

    def test_usage_rejects_missing_cache_impossible_totals_and_booleans(self):
        for mode in ('cache', 'total', 'bool', 'subset'):
            value = response()
            if mode == 'cache':
                del value['usage']['prompt_tokens_details']
            elif mode == 'total':
                value['usage']['total_tokens'] += 1
            elif mode == 'bool':
                value['usage']['prompt_tokens'] = True
            else:
                value['usage']['prompt_tokens_details']['cached_tokens'] = 2000
            with self.assertRaises(c.Stop):
                c.usage(value)

    def test_identical_direct_counts_pass_with_changing_cache_and_output(self):
        records = [{'prompt_tokens': 1500, 'error': 'NONE', 'body_sha256': 'a' * 64,
                    'model': c.MODEL, 'route': 'DIRECT', 'cached_tokens': n * 100, 'completion_tokens': n + 2} for n in range(5)]
        self.assertEqual(c.repeatability(records)['absolute_spread'], 0)
        records[3]['prompt_tokens'] += 1
        with self.assertRaises(c.Stop) as error:
            c.repeatability(records)
        self.assertEqual(str(error.exception), 'ACCOUNTING_INCONSISTENT')

    def test_byte_variance_or_too_few_calls_cannot_pass_repeatability(self):
        records = [{'prompt_tokens': 1500, 'error': 'NONE', 'body_sha256': 'a' * 64, 'model': c.MODEL, 'route': 'DIRECT'}] * 5
        with self.assertRaises(c.Stop):
            c.repeatability(records[:4])
        records[-1] = records[-1] | {'body_sha256': 'b' * 64}
        with self.assertRaises(c.Stop):
            c.repeatability(records)

    def test_ledger_preserves_inherited_spend_and_failed_full_reserves(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            self.assertEqual(ledger.admit(13) * 13, Decimal('.0878592'))
            reserve = ledger.reserve(b'{}')
            self.assertEqual(ledger.charged, reserve)
            restored = c.Ledger(c.config(), temp)
            self.assertEqual(restored.charged, reserve)
            self.assertEqual(restored.attempts, 1)
            for _ in range(12):
                restored.reserve(b'{}')
            with self.assertRaises(c.Stop):
                restored.reserve(b'{}')

    def test_changed_inherited_ledger_stops_before_dispatch(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            with patch.object(c, 'inherited', return_value=BASE | {'attempts': 88}), self.assertRaises(c.Stop):
                ledger.reserve(b'{}')

    def test_cost_and_prediction_remain_separate(self):
        self.assertNotEqual(c.cost(c.config(), 1500, 0, 512), c.cost(c.config(), 1500, 0, 3))

    def test_all_fragmentation_offsets_and_unicode_remain_intact(self):
        raw = wire('नमस्ते 🌍')
        for split in range(len(raw) + 1):
            parser = c.SSE()
            parser.feed(raw[:split])
            parser.feed(raw[split:])
            parser.finish()
            self.assertEqual(parser.content, 'नमस्ते 🌍')
        parser = c.SSE()
        for byte in raw:
            parser.feed(bytes([byte]))
        parser.finish()
        self.assertEqual(parser.content, 'नमस्ते 🌍')

    def test_partial_stream_and_data_after_done_are_rejected(self):
        parser = c.SSE()
        parser.feed(wire()[:-8])
        with self.assertRaises(c.Stop):
            parser.finish()
        with self.assertRaises(c.Stop):
            c.SSE().feed(wire() + b'data: {}\n\n')

    def test_malformed_json_fuzz_returns_fixed_errors(self):
        rng = random.Random(117)
        for _ in range(200):
            raw = rng.randbytes(rng.randrange(1, 80)).replace(b'\n', b'x')
            try:
                parser = c.SSE()
                parser.feed(b'data: ' + raw + b'\n\n')
                parser.finish()
            except c.Stop as error:
                self.assertIn(str(error), c.ERRORS)
                self.assertNotIn(SECRET, str(error))


class RequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_priced_proof_follows_accounting_without_replaying_successes(self):
        from test_deterministic_adapter import prices
        price, caps = prices()
        providers = SimpleNamespace(original_route=lambda model: None, pricing=lambda route: price, capabilities=lambda route: caps)
        config = c.config() | {'minimum_interval_seconds': 0,
                              'optimization_infrastructure_usd_per_second': '.001', 'latency_penalty_usd_per_ms': '0'}
        count, outbound = 0, None
        async def handler(request):
            nonlocal count, outbound
            if request.url.path == '/health/ready':
                return httpx.Response(200, json={'status': 'ready'})
            if request.url.path == '/__economic_probe':
                return httpx.Response(200, json={'outbound': outbound, 'provider_request_id': 'req_TEST_123', 'gateway_prepare_latency_ms': 1})
            count += 1
            outbound = c.body_metadata(request.content)
            data = json.loads(request.content)
            text, inputs = ('READY', 1500) if count < 12 else ('50', 5000 if count == 12 else 300)
            if data['stream']:
                return httpx.Response(200, headers={'x-request-id': 'req_TEST_123'}, stream=Chunks([wire(text, prompts=inputs)]))
            return httpx.Response(200, headers={'x-request-id': 'req_TEST_123'}, json=response(text, prompts=inputs))
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), patch.object(c, 'inherited', return_value=BASE), patch.object(c, 'predict', return_value=(
                SimpleNamespace(original_input_tokens=1200, tokenizer_confidence=.35), Decimal('.0013'))), contextlib.redirect_stdout(io.StringIO()), patch(
                'siriusx_optimizer.runtime_config.RuntimeConfig.from_env', return_value=SimpleNamespace(services=lambda: (providers, None, None, None))):
            ledger = c.Ledger(config, temp)
            state = {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'repeatability': None}
            with patch.object(c.httpx, 'AsyncClient', wraps=lambda **kwargs: httpx_client(transport=httpx.MockTransport(handler), **kwargs)):
                await c.run(KEY, config, ledger, state)
            c.validate_state(state)
            self.assertEqual(state['status'], 'PROOF_COMPLETE')
            self.assertEqual(count, 13)
            self.assertEqual(ledger.attempts, 13)
            self.assertEqual(state['economic_proof']['billing_reconciliation'], 'UNVERIFIED')
            self.assertGreater(float(state['economic_proof']['net_saving_at_configured_rates_usd']), .001)
            c.report(state, ledger)

    async def test_complete_eleven_call_batch_preserves_caps_and_disables_unpriced_proof(self):
        calls, outbound = [], None
        config = c.config() | {'minimum_interval_seconds': 0}
        async def handler(request):
            nonlocal outbound
            if request.url.path == '/health/ready':
                return httpx.Response(200, json={'status': 'ready'})
            if request.url.path == '/__economic_probe':
                return httpx.Response(200, json={'outbound': outbound, 'provider_request_id': 'req_TEST_123'})
            calls.append(('DIRECT' if request.url.host == 'api.openai.com' else 'SIRIUSX', json.loads(request.content)['stream']))
            outbound = c.body_metadata(request.content)
            cached = min(1000, len(calls) * 100)
            if calls[-1][1]:
                return httpx.Response(200, headers={'x-request-id': 'req_TEST_123'}, stream=Chunks([wire(cached=cached)]))
            return httpx.Response(200, headers={'x-request-id': 'req_TEST_123'}, json=response(cached=cached))
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), patch.object(c, 'inherited', return_value=BASE), patch.object(c, 'predict', return_value=(
                SimpleNamespace(original_input_tokens=1200, tokenizer_confidence=.35), Decimal('.0013'))), contextlib.redirect_stdout(io.StringIO()):
            ledger = c.Ledger(config, temp)
            state = {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'repeatability': None}
            with patch.object(c.httpx, 'AsyncClient', wraps=lambda **kwargs: httpx_client(transport=httpx.MockTransport(handler), **kwargs)):
                await c.run(KEY, config, ledger, state)
            self.assertEqual(state['status'], 'ACCOUNTING_COMPLETE')
            self.assertEqual(ledger.attempts, 11)
            self.assertEqual(calls[5:], [('DIRECT', True), ('SIRIUSX', True)] * 3)
            self.assertNotIn('economic_proof', state)
            self.assertEqual(state['repeatability']['absolute_spread'], 0)
            for path in Path(temp).rglob('*'):
                if path.is_file():
                    self.assertNotIn(KEY, path.read_text())
                    self.assertNotIn(SECRET, path.read_text())

    async def test_unknown_raw_payload_is_rejected_before_reservation_or_io(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: self.fail('UNEXPECTED_DISPATCH'))) as client:
                with self.assertRaises(c.Stop):
                    await c.observe(client, c.config(), ledger, 'DIRECT', False, KEY, 1,
                                    request_payload={'messages': [{'content': SECRET}]})
            self.assertEqual(ledger.attempts, 0)

    async def exercise(self, route='DIRECT', stream=False, mode='PASS'):
        calls, outbound = [], None
        config = c.config()
        async def handler(request):
            nonlocal outbound
            if request.method == 'GET':
                return httpx.Response(200, json={'outbound': outbound, 'provider_request_id': 'req_TEST_123'})
            calls.append(1)
            outbound = c.body_metadata(request.content)
            if mode == 'TIMEOUT':
                raise httpx.ReadTimeout(SECRET)
            if mode == 'HTTP':
                return httpx.Response(401, text=SECRET)
            text = SECRET if mode == 'QUALITY' else 'READY'
            if stream:
                raw = wire(text)
                return httpx.Response(200, headers={'x-request-id': 'req_TEST_123', 'content-type': 'text/event-stream'}, stream=Chunks([raw[:7], raw[7:]]))
            return httpx.Response(200, headers={'x-request-id': 'req_TEST_123'}, json=response(text))
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE), patch.object(c, 'predict', return_value=(
                SimpleNamespace(original_input_tokens=1200, tokenizer_confidence=.35), Decimal('.0013'))):
            ledger = c.Ledger(config, temp)
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    record = await c.observe(client, config, ledger, route, stream, KEY, 1)
            encoded = json.dumps(record) + output.getvalue() + ledger.path.read_text()
            self.assertNotIn(SECRET, encoded)
            self.assertNotIn(KEY, encoded)
            return record, len(calls), ledger.charged

    async def test_nonstream_and_stream_both_routes_metadata_parity(self):
        for route in ('DIRECT', 'SIRIUSX'):
            for stream in (False, True):
                record, calls, _ = await self.exercise(route, stream)
                self.assertEqual(record['error'], 'NONE')
                self.assertEqual(calls, 1)
                self.assertEqual(record['provider_request_id'], 'req_TEST_123')
                self.assertIsNone(record['provider_exposed_cost_usd'])
                self.assertEqual(record['input_absolute_prediction_error'], 300)

    async def test_provider_failure_and_quality_failure_are_never_retried(self):
        for mode in ('TIMEOUT', 'HTTP', 'QUALITY'):
            record, calls, reserve = await self.exercise(mode=mode)
            self.assertNotEqual(record['error'], 'NONE')
            self.assertEqual(calls, 1)
            self.assertEqual(reserve, Decimal('.0067584'))

    async def test_observer_rejects_unknown_body_before_forwarding(self):
        from time import perf_counter
        probe = {'outbound': None, 'provider_request_id': None, 'started': perf_counter()}
        token = observer.CURRENT.set(probe)
        try:
            with self.assertRaises(ValueError) as error:
                await observer.request_hook(httpx.Request('POST', c.ENDPOINT, json={'content': SECRET}))
            self.assertNotIn(SECRET, str(error.exception))
            self.assertIsNone(probe['outbound'])
            body = json.dumps(c.payload(True), ensure_ascii=False, separators=(',', ':')).encode()
            await observer.request_hook(httpx.Request('POST', c.ENDPOINT, content=body))
            self.assertEqual(probe['outbound'], c.body_metadata(body))
        finally:
            observer.CURRENT.reset(token)

    async def test_malicious_request_id_never_reaches_probe(self):
        probe = {}
        token = observer.CURRENT.set(probe)
        try:
            await observer.response_hook(httpx.Response(200, headers={'x-request-id': 'authorization-SECRET'}))
            self.assertIsNone(probe['provider_request_id'])
        finally:
            observer.CURRENT.reset(token)

    async def test_guard_rejects_sensitive_labels_and_nested_content(self):
        record, _, _ = await self.exercise()
        for fields in ({'route': SECRET}, {'provider_request_id': SECRET}, {'usage_priced_cost_usd': SECRET}):
            value = c.Record(**(record | fields))
            with self.assertRaises(c.Stop) as error:
                c.checked_record(value)
            self.assertNotIn(SECRET, str(error.exception))
        with self.assertRaises(TypeError):
            c.Record(**(record | {'messages': [{'content': SECRET}]}))


if __name__ == '__main__':
    unittest.main()
