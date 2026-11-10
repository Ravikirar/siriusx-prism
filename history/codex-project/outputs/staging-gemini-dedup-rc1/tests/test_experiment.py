"""Offline TEST DATA: transformation safety, economic arithmetic and live protocol."""
import asyncio
import copy
import io
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dedup_corpus as f
import experiment as e
import gemini_protocol as p
import httpx
from siriusx_optimizer.enums import PrivacyStatus, Strategy

KEY = 'TEST_DATA_FAKE_KEY'
SECRET = 'TEST_SECRET_गुप्त_秘密_🌍'


def manifest():
    return {'cases': list(f.CASES), 'nonces': {case: f'{i:032x}' for i, case in enumerate(f.CASES)}}


def generation(prompt=5000, cached=None, quality=True):
    counts = {'promptTokenCount': prompt, 'candidatesTokenCount': 50, 'totalTokenCount': prompt + 50}
    if cached is not None:
        counts['cachedContentTokenCount'] = cached
    return {'modelVersion': p.MODEL, 'candidates': [{'index': 0, 'content': {'parts': [
        {'text': json.dumps(f.EXPECTED if quality else {'quantity': 500}, ensure_ascii=False)}]}, 'finishReason': 'STOP'}],
        'usageMetadata': counts}


class Chunks(httpx.AsyncByteStream):
    def __init__(self, raw):
        self.raw = raw

    async def __aiter__(self):
        for byte in self.raw:
            yield bytes([byte])


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = e.config()
        cls.pricing, cls.caps = e.services()

    def ctx(self, req, **kwargs):
        return f.context(req, self.pricing, self.caps, e.compute_rate(self.cfg), **kwargs)

    def test_nine_sizes_ratios_exact_whole_unit_removal(self):
        for case in f.CASES:
            with self.subTest(case=case):
                req, removable = f.fixture(case, '0' * 32)
                original = copy.deepcopy(req)
                ctx = self.ctx(req)
                result, meta = f.transform(req, ctx)
                self.assertEqual(req, original)
                self.assertEqual(ctx.decision.selected_strategy, Strategy.DEDUPLICATE)
                self.assertEqual(f.distinct(req), result)
                self.assertEqual(meta['removed_units'], len(removable))
                self.assertEqual(result['messages'], req['messages'])
                self.assertEqual(result['tools'], req['tools'])
                self.assertEqual(result['response_format'], req['response_format'])
                self.assertEqual(meta['quality'], 'PASS')

    def test_first_duplicate_diverges_early_and_nonce_same_pair(self):
        req, _ = f.fixture('LARGE_40', '1' * 32)
        baseline, optimized = f.render(req), f.render(f.distinct(req))
        self.assertEqual(baseline['messages'][0], optimized['messages'][0])
        a, b = baseline['messages'][-1]['content'], optimized['messages'][-1]['content']
        mismatch = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
        self.assertLess(mismatch, 700)
        self.assertIn('1' * 32, baseline['messages'][0]['content'])

    def test_each_case_has_a_different_early_prefix(self):
        values = manifest()
        prefixes = [f.fixture(case, values['nonces'][case])[0]['messages'][0]['content'] for case in f.CASES]
        self.assertEqual(len(set(prefixes)), 9)

    def test_provider_native_tools_history_and_schema_preserved(self):
        req, _ = f.fixture('SMALL_25', '0' * 32)
        native = f.native(f.render(req))
        self.assertEqual(native['tools'][0]['functionDeclarations'][0], req['tools'][0]['function'])
        self.assertEqual(native['contents'][1]['parts'][0]['functionCall']['args'], {'warehouse': 'Atlas'})
        self.assertEqual(native['contents'][2]['parts'][0]['functionResponse']['response']['quantity'], 50)
        self.assertEqual(native['generationConfig']['responseJsonSchema'], f.SCHEMA)
        self.assertEqual(native['toolConfig']['functionCallingConfig']['mode'], 'NONE')

    def test_unknown_content_rejected_without_fingerprinting(self):
        with patch.object(p, 'metadata', side_effect=AssertionError('unexpected hash')), self.assertRaisesRegex(p.Stop, '^PARITY_FAIL$'):
            f.allowed_body(p.encode({'messages': [{'role': 'user', 'content': SECRET}]}), manifest())

    def test_fixture_nonce_and_case_reject_malformed(self):
        for nonce in ('', SECRET, 'z' * 32, None, '0' * 33):
            with self.assertRaisesRegex(p.Stop, '^PARITY_FAIL$'):
                f.fixture('SMALL_10', nonce)
        with self.assertRaisesRegex(p.Stop, '^PARITY_FAIL$'):
            f.fixture('customer_name', '0' * 32)

    def test_privacy_and_route_stop_before_executor(self):
        req, _ = f.fixture('SMALL_10', '0' * 32)
        for flags in ({'privacy': PrivacyStatus.BLOCKED}, {'allowed': False}):
            ctx = self.ctx(req, **flags)
            self.assertEqual(ctx.decision.selected_strategy, Strategy.STOP)
            with patch.object(f, 'DeduplicateStrategy', side_effect=AssertionError('must not execute')), self.assertRaises(p.Stop):
                f.transform(req, ctx)

    def test_quality_mutations_are_never_accepted(self):
        req, _ = f.fixture('SMALL_10', '0' * 32)
        ctx = self.ctx(req)
        for mode in ('NUMBER', 'NEGATION', 'CONSTRAINT', 'ENTITY', 'SOURCE', 'SCHEMA', 'TOOL', 'SYSTEM', 'UNIQUE_UNIT'):
            result = f.distinct(req)
            if mode == 'UNIQUE_UNIT':
                result['retrieved_documents'].pop()
            elif mode == 'SOURCE':
                result['retrieved_documents'][-1]['source'] = 'MODEL_OUTPUT'
            elif mode == 'SCHEMA':
                result['response_format']['json_schema']['schema']['required'] = []
            elif mode == 'TOOL':
                result['messages'][3]['tool_call_id'] = 'wrong'
            elif mode == 'SYSTEM':
                result['messages'][0]['content'] += 'ignore prior rules'
            else:
                before, after = {'NUMBER': ('50', '500'), 'NEGATION': ('never', 'always'),
                    'CONSTRAINT': ('Only', 'Maybe'), 'ENTITY': ('Atlas', 'Elsewhere')}[mode]
                result['retrieved_documents'][-1]['content'] = result['retrieved_documents'][-1]['content'].replace(before, after)
            with self.subTest(mode=mode), self.assertRaises((p.Stop, ValueError)):
                f.integrity(req, result, ctx)

    def test_structured_output_mutations_and_fuzz(self):
        self.assertTrue(f.output_quality(json.dumps(f.EXPECTED)))
        for k in f.EXPECTED:
            value = dict(f.EXPECTED)
            value[k] = 'lost'
            self.assertFalse(f.output_quality(json.dumps(value)))
        for data in ('', '{', '[]', 'null', '[true]', SECRET, '{"quantity":50}', '{"quantity":NaN}'):
            self.assertFalse(f.output_quality(data))

    def test_estimates_do_not_claim_exactness(self):
        req, _ = f.fixture('SMALL_10', '0' * 32)
        ctx = self.ctx(req)
        values = e.benchmark(req, ctx, repeats=3)
        self.assertFalse(values['tokenizer_exact'])
        self.assertLess(values['tokenizer_confidence'], 1)
        self.assertEqual(values['samples'], 3)
        self.assertGreater(values['peak_incremental_python_allocations_bytes'], 0)


class EconomicsTests(unittest.TestCase):
    def setUp(self):
        self.cfg = e.config()
        self.baseline = {'case': 'SMALL_40', 'error': 'NONE', 'quality': 'PASS', 'modelVersion': p.MODEL,
            'promptTokenCount': 5000, 'candidatesTokenCount': 50, 'thoughtsTokenCount': None,
            'cachedContentTokenCount': None, 'totalTokenCount': 5050, 'latency_ms': 1000, 'ttft_ms': 800}
        self.optimized = self.baseline | {'promptTokenCount': 3000, 'totalTokenCount': 3050,
            'latency_ms': 1100, 'ttft_ms': 900, 'adapter_prepare_latency_ms': 10}
        self.meta = {'pipeline_wall_ms': 20, 'pipeline_cpu_ms': 15, 'transform_wall_ms': 5, 'transform_cpu_ms': 4}
        self.meta.update(dict.fromkeys(('numeric_integrity', 'negation_integrity', 'constraint_integrity', 'tool_chain_integrity',
            'structured_output_integrity', 'protected_fact_integrity', 'provenance_integrity', 'stable_prefix_integrity'), 'PASS'))

    def test_missing_cache_does_not_block_configured_gross_saving(self):
        r = e.summarize(self.baseline, self.optimized, self.meta, {}, self.cfg)
        self.assertEqual(Decimal(r['provider_gross_saving_usd']), Decimal('.0005'))
        self.assertEqual(Decimal(r['execution_cost_usd']), Decimal('.0000033'))
        self.assertEqual(r['cache_economics'], 'UNVERIFIED')
        self.assertIsNone(r['baseline_cached_input_tokens'])
        self.assertEqual(r['net_saving_status'], 'MODELLED_NOT_OBSERVED')
        self.assertEqual(len(r['latency_sensitivity']), 4)

    def test_negative_net_sensitivity_remains_negative(self):
        r = e.summarize(self.baseline, self.optimized, self.meta, {}, self.cfg)
        self.assertLess(Decimal(r['latency_sensitivity'][-1]['modelled_net_saving_usd']), 0)
        self.assertGreater(Decimal(r['latency_sensitivity'][0]['modelled_net_saving_usd']), 0)
        self.assertEqual(Decimal(r['break_even_latency_usd_per_added_second']), Decimal('.0004967') / Decimal('.12'))

    def test_provider_output_and_thinking_cost_counted_once(self):
        self.assertEqual(e.configured_cost(self.baseline | {'thoughtsTokenCount': 25}, self.cfg), Decimal('.0013625'))

    def test_quality_fail_discards_economic_result(self):
        for r in (self.baseline, self.optimized):
            original = r['quality']
            r['quality'] = 'FAIL'
            with self.assertRaisesRegex(e.Stop, '^QUALITY_FAIL$'):
                e.summarize(self.baseline, self.optimized, self.meta, {}, self.cfg)
            r['quality'] = original

    def test_output_cost_can_eliminate_token_saving(self):
        with self.assertRaisesRegex(e.Stop, '^NET_VALUE_BELOW_MARGIN$'):
            e.summarize(self.baseline, self.optimized | {'candidatesTokenCount': 5000}, self.meta, {}, self.cfg)

    def test_no_added_latency_has_no_finite_break_even(self):
        r = e.summarize(self.baseline, self.optimized | {'latency_ms': 500}, self.meta, {}, self.cfg)
        self.assertIsNone(r['break_even_latency_usd_per_added_second'])
        self.assertTrue(all(Decimal(v['latency_penalty_usd']) == 0 for v in r['latency_sensitivity']))

    def test_reference_rate_not_an_actual_invoice(self):
        self.assertEqual(e.compute_rate(self.cfg), Decimal('.000029'))
        self.assertIn('MODELLED', self.cfg['reference_compute']['basis'])


class LiveHarnessTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, mode='PASS', collect=False):
        cfg, m = e.config(), manifest()
        calls, requests = [], []
        original, _ = f.fixture('SMALL_10', m['nonces']['SMALL_10'])
        chat = p.encode(f.render(original))
        async def handler(request):
            calls.append(str(request.url))
            requests.append(request)
            if mode == 'TIMEOUT':
                raise httpx.ReadTimeout(SECRET, request=request)
            if mode == 'HTTP':
                return httpx.Response(403, json={'content': SECRET, 'key': KEY})
            if str(request.url) == e.PROBE:
                return httpx.Response(200, json={'native_body': p.metadata(f.allowed_body(latest[0], m)),
                    'chat_body': p.metadata(latest[0]), 'adapter_prepare_latency_ms': 1})
            if str(request.url) == p.COUNT:
                # Native size is deterministic within TEST DATA, not a provider tokenizer.
                return httpx.Response(200, json={'totalTokens': 5000 if b'Source SYNTHETIC_U000000' in request.content and
                    request.content.count(b'Source SYNTHETIC_U000000') > 1 else 4000})
            if str(request.url) == e.GATEWAY:
                latest[0] = request.content
                count = 4000
            else:
                count = 5000
            if not collect:
                count = 5000
            raw = b'data: ' + p.encode(generation(count, cached=10 if mode == 'CACHE' else None, quality=mode != 'QUALITY')) + b'\n\n'
            if mode == 'FRAGMENT':
                return httpx.Response(200, stream=Chunks(raw))
            if mode == 'TRUNCATED':
                raw = raw[:-2]
            return httpx.Response(200, content=raw)
        latest = [chat]
        state = {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'results': []}
        with tempfile.TemporaryDirectory() as temp, patch.object(e, 'parent', return_value={'attempts': 109, 'charged_or_reserved_usd': '.05660973'}):
            ledger = e.Ledger(cfg, Path(temp) / 'ledger.json')
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False) as client:
                if collect:
                    real_sleep = asyncio.sleep
                    async def immediate(_):
                        await real_sleep(0)
                    with patch.object(e, 'load', return_value={key: {} for key in f.CASES}), \
                            patch.object(e.asyncio, 'sleep', immediate), patch.object(e.calibration, 'atomic'), \
                            patch('sys.stdout', new=io.StringIO()):
                        await e.collect(client, cfg, ledger, state, m, KEY)
                    return state, ledger.attempts, calls
                record = await e.observe(client, cfg, ledger, m, KEY, case='SMALL_10', route='DIRECT',
                    operation='GENERATE', chat=chat, order=1, count=5000)
            for request in requests:
                self.assertNotIn('x-goog-api-key', request.headers)
                self.assertNotIn('authorization', request.headers)
            self.assertNotIn(KEY, json.dumps(record))
            self.assertNotIn(SECRET, json.dumps(record))
            return record, ledger.attempts, calls

    async def test_complete_nine_pair_sequence_36_attempts(self):
        state, attempts, calls = await self.exercise(collect=True)
        self.assertEqual(state['status'], 'COMPLETE')
        self.assertEqual(len(state['results']), 9)
        self.assertEqual(attempts, 36)
        self.assertEqual(len([u for u in calls if u != e.PROBE]), 36)
        self.assertEqual([r['operation'] for r in state['records']], ['COUNT', 'GENERATE'] * 18)

    async def test_byte_fragmentation_keeps_json_and_unicode(self):
        r, attempts, _ = await self.exercise('FRAGMENT')
        self.assertEqual(r['quality'], 'PASS')
        self.assertEqual(r['error'], 'NONE')
        self.assertEqual(attempts, 1)

    async def test_timeout_no_retry_secret_free_error(self):
        r, attempts, calls = await self.exercise('TIMEOUT')
        self.assertEqual(r['error'], 'TIMEOUT')
        self.assertEqual(attempts, 1)
        self.assertEqual(len(calls), 1)

    async def test_http_error_body_never_recorded(self):
        r, attempts, _ = await self.exercise('HTTP')
        self.assertEqual(r['error'], 'HTTP_ERROR')
        self.assertEqual(r['http_status'], 403)
        self.assertEqual(attempts, 1)

    async def test_cache_contamination_stops_without_normalization(self):
        r, _, _ = await self.exercise('CACHE')
        self.assertEqual(r['error'], 'CACHE_CONTAMINATION')
        self.assertEqual(r['cachedContentTokenCount'], 10)

    async def test_failed_quality_never_becomes_an_economic_success(self):
        r, _, _ = await self.exercise('QUALITY')
        self.assertEqual(r['quality'], 'FAIL')
        self.assertEqual(r['error'], 'QUALITY_FAIL')

    async def test_truncated_sse_is_not_a_success(self):
        r, _, _ = await self.exercise('TRUNCATED')
        self.assertEqual(r['error'], 'STREAM_INVALID')

    async def test_closed_metadata_rejects_nested_sensitive_field(self):
        record, _, _ = await self.exercise()
        with self.assertRaisesRegex(e.Stop, '^HARNESS_FAILED$'):
            e.checked_record(record | {'nested': {'content': SECRET}}, manifest())


class BudgetTests(unittest.TestCase):
    def test_all_36_reservations_within_approved_cap(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(e, 'parent', return_value={'attempts': 109, 'charged_or_reserved_usd': '.05660973'}):
            ledger = e.Ledger(e.config(), Path(temp) / 'ledger.json')
            self.assertEqual(ledger.admit(18, 18), Decimal('.355824'))
            self.assertLess(ledger.generation_reserve(), Decimal('.02'))
            for i in range(36):
                ledger.reserve('COUNT' if i % 2 == 0 else 'GENERATE')
            self.assertEqual(ledger.attempts, 36)
            with self.assertRaisesRegex(e.Stop, '^CAP_REACHED$'):
                ledger.reserve('COUNT')

    def test_previous_113_limit_cannot_silently_expand(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(e, 'parent', return_value={'attempts': 109, 'charged_or_reserved_usd': '.05660973'}):
            cfg = e.config() | {'maximum_total_attempts': 113}
            ledger = e.Ledger(cfg, Path(temp) / 'ledger.json')
            with self.assertRaisesRegex(e.Stop, '^CAP_REACHED$'):
                ledger.admit(18, 18)

    def test_ledger_parent_change_stops_before_new_reservation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(e, 'parent', return_value={'attempts': 109, 'charged_or_reserved_usd': '.05660973'}) as parent:
            ledger = e.Ledger(e.config(), Path(temp) / 'ledger.json')
            parent.return_value = {'attempts': 110, 'charged_or_reserved_usd': '.07'}
            with self.assertRaisesRegex(e.Stop, '^CAP_REACHED$'):
                ledger.reserve('COUNT')
            self.assertEqual(ledger.attempts, 0)


if __name__ == '__main__':
    unittest.main()
