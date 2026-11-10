"""All mocked usage/pricing here is TEST DATA. No network or real credentials."""
import contextlib
import io
import json
import os
import random
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gemini_calibration as c
import gemini_proof as proof
import gemini_protocol as p
from dedup_adapter import canonical, prepare, synthetic_request
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus

KEY = 'TEST_ONLY_KEY_NO_REAL_CREDENTIAL'
SECRET = 'TEST_SECRET_गुप्त_秘密_🌍'
BASE = {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'}
ASYNC_CLIENT = httpx.AsyncClient


def fixture(text=p.EXPECTED, prompt=2500, cached=0, output=12, thoughts=3):
    return {'modelVersion': p.MODEL, 'candidates': [{'index': 0, 'finishReason': 'STOP',
        'content': {'role': 'model', 'parts': [{'text': text}]}}],
        'usageMetadata': {'promptTokenCount': prompt, 'cachedContentTokenCount': cached,
            'candidatesTokenCount': output, 'thoughtsTokenCount': thoughts, 'totalTokenCount': prompt + output + thoughts}}


def wire(text=p.EXPECTED, prompt=2500, cached=0):
    values = [{'modelVersion': p.MODEL, 'candidates': [{'index': 0, 'content': {'parts': [{'text': ch}]}}],
        'usageMetadata': {'promptTokenCount': prompt}} for ch in text]
    end = fixture('', prompt=prompt, cached=cached)
    values.append(end)
    return b''.join(b'data: ' + p.encode(v) + b'\r\n\r\n' for v in values)


class Chunks(httpx.AsyncByteStream):
    def __init__(self, values):
        self.values = values

    async def __aiter__(self):
        for value in self.values:
            yield value


def prices():
    return (ProviderPricing(provider='GEMINI', model=p.MODEL, input_cost_per_million=.25,
        cached_input_cost_per_million=.025, output_cost_per_million=1.5),
        ProviderCapabilities(provider='GEMINI', model=p.MODEL, supports_prompt_cache=True,
            supports_native_compaction=False, supports_streaming=True, supports_tools=False,
            supports_vision=False, context_window=24576, cache_minimum_tokens=24576, cache_requires_exact_prefix=True))


class ProtocolTests(unittest.TestCase):
    def test_native_mapping_preserves_unicode_invariant_and_generation_fields(self):
        source = p.payload(True)
        target = p.to_native(source)
        self.assertEqual(target['systemInstruction']['parts'][0]['text'], source['messages'][0]['content'])
        self.assertIn('नमस्ते🌍', target['contents'][0]['parts'][0]['text'])
        self.assertEqual(target['generationConfig']['thinkingConfig'], {'thinkingLevel': 'minimal'})
        self.assertFalse(target['store'])
        self.assertEqual(p.to_native(p.payload(False)), target)

    def test_count_uses_full_request_including_system_and_same_model(self):
        native = p.native_for_chat(p.encode(p.payload(True)))
        counted = json.loads(p.count_body(native))['generateContentRequest']
        self.assertEqual(counted.pop('model'), 'models/' + p.MODEL)
        self.assertEqual(counted, json.loads(native))

    def test_unknown_fixture_cannot_be_mapped_or_hashed(self):
        with self.assertRaisesRegex(p.Stop, '^PARITY_FAIL$'):
            p.native_for_chat(p.encode({'messages': [{'content': SECRET}]}))

    def test_usage_thinking_total_and_cached_subset(self):
        value = p.usage(fixture(prompt=10000, cached=8000, output=10, thoughts=20))
        priced = p.prices(c.config(), value)
        self.assertEqual(Decimal(priced['provider_cost_estimate_usd']), Decimal('.000745'))
        self.assertEqual(value['totalTokenCount'], 10030)

    def test_missing_cache_is_unknown_and_cost_is_a_range(self):
        data = fixture()
        del data['usageMetadata']['cachedContentTokenCount']
        value = p.usage(data)
        self.assertIsNone(value['cachedContentTokenCount'])
        priced = p.prices(c.config(), value)
        self.assertIsNone(priced['provider_cost_estimate_usd'])
        self.assertLess(Decimal(priced['provider_cost_lower_bound_usd']), Decimal(priced['provider_cost_upper_bound_usd']))

    def test_missing_thoughts_only_passes_when_total_proves_no_extra_tokens(self):
        data = fixture(thoughts=0)
        del data['usageMetadata']['thoughtsTokenCount']
        self.assertIsNone(p.usage(data)['thoughtsTokenCount'])
        data['usageMetadata']['totalTokenCount'] += 1
        with self.assertRaisesRegex(p.Stop, '^USAGE_INVALID$'):
            p.usage(data)

    def test_invalid_usage_bool_negative_cached_total_and_tool_tokens(self):
        for key, value in [('promptTokenCount', True), ('cachedContentTokenCount', 999999),
                ('candidatesTokenCount', -1), ('thoughtsTokenCount', .2), ('totalTokenCount', 1), ('toolUsePromptTokenCount', 1)]:
            with self.subTest(key=key), self.assertRaises(p.Stop):
                data = fixture()
                data['usageMetadata'][key] = value
                p.usage(data)

    def test_model_versions_are_closed(self):
        self.assertEqual(p.model_id(p.MODEL + '-001'), p.MODEL + '-001')
        for value in (SECRET, p.MODEL + '-preview', 'gemini-2.5-flash', None):
            with self.assertRaisesRegex(p.Stop, '^MODEL_MISMATCH$'):
                p.model_id(value)

    def test_all_sse_fragmentation_offsets_and_split_utf8(self):
        raw = wire()
        for offset in range(len(raw) + 1):
            parser = p.SSE()
            parser.feed(raw[:offset])
            parser.feed(raw[offset:])
            parser.finish()
            self.assertEqual(parser.text, p.EXPECTED)
            self.assertEqual(parser.counts['candidatesTokenCount'], 12)
        parser = p.SSE()
        for byte in raw:
            parser.feed(bytes([byte]))
        parser.finish()
        self.assertEqual(parser.text, p.EXPECTED)

    def test_multiple_native_sse_usage_is_cumulative_not_summed(self):
        parser = p.SSE()
        parser.feed(wire())
        parser.finish()
        self.assertEqual(parser.counts['promptTokenCount'], 2500)
        self.assertEqual(parser.counts['totalTokenCount'], 2515)

    def test_partial_sse_missing_stop_and_text_after_stop_rejected(self):
        parser = p.SSE()
        parser.feed(wire()[:-5])
        with self.assertRaises(p.Stop):
            parser.finish()

    def test_early_usage_cannot_replace_missing_terminal_usage(self):
        data = fixture()
        del data['candidates'][0]['finishReason']
        terminal = fixture('')
        del terminal['usageMetadata']
        parser = p.SSE()
        parser.feed(b'data: ' + p.encode(data) + b'\n\n' + b'data: ' + p.encode(terminal) + b'\n\n')
        with self.assertRaisesRegex(p.Stop, '^STREAM_INVALID$'):
            parser.finish()
        parser = p.SSE()
        with self.assertRaises(p.Stop):
            parser.feed(wire() + b'data: ' + p.encode(fixture('extra')) + b'\n\n')
        parser = p.SSE()
        data = fixture()
        del data['candidates'][0]['finishReason']
        parser.feed(b'data: ' + p.encode(data) + b'\n\n')
        with self.assertRaises(p.Stop):
            parser.finish()

    def test_malformed_sse_and_message_fuzz_never_exposes_secret(self):
        rng = random.Random(23)
        for _ in range(200):
            raw = b'data: ' + bytes(rng.randrange(256) for _ in range(rng.randrange(2, 150))) + SECRET.encode() + b'\n\n'
            try:
                parser = p.SSE()
                parser.feed(raw)
                parser.finish()
            except p.Stop as exc:
                self.assertIn(str(exc), p.CODES)
                self.assertNotIn(SECRET, str(exc))
        for value in ([], None, {'messages': SECRET}, {'model': p.MODEL, 'messages': []}):
            with self.assertRaises(p.Stop):
                p.to_native(value)

    def test_ledger_reserves_every_http_call_and_preserves_restart(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            self.assertEqual(ledger.admit(13, 13), Decimal('.102856'))
            ledger.reserve('COUNT')
            ledger.reserve('GENERATE')
            restarted = c.Ledger(c.config(), temp)
            self.assertEqual(restarted.attempts, 2)
            self.assertEqual(restarted.charged, Decimal('.007912'))
            for _ in range(12):
                restarted.reserve('COUNT')
                restarted.reserve('GENERATE')
            with self.assertRaises(p.Stop):
                restarted.reserve('COUNT')

    def test_changed_parent_budget_or_lower_attempt_limit_blocks_admission(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config() | {'maximum_total_attempts': 100}, temp)
            with self.assertRaises(p.Stop):
                ledger.admit(11, 11)
            with patch.object(c, 'inherited', return_value=BASE | {'attempts': 88}), self.assertRaises(p.Stop):
                ledger.reserve('COUNT')

    def test_tampered_records_and_nested_journals_are_refused(self):
        state = c.prepared() | {'secret': {'api_key': SECRET}}
        with self.assertRaisesRegex(p.Stop, '^HARNESS_FAILED$'):
            c.validate_state(state)
        body = p.encode(p.payload(False))
        value = c.empty_record(1, 'COUNT', 'DIRECT', False, body, p.native_for_chat(body))
        value.update(error='HTTP_ERROR', latency_ms=10, messages=[SECRET])
        with self.assertRaisesRegex(p.Stop, '^HARNESS_FAILED$'):
            c.checked_record(value)

    def test_keyless_prepare_never_reads_key_or_dispatches(self):
        cfg = c.config()
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), patch.object(c, 'config', return_value=cfg), \
                patch.object(c, 'inherited', return_value=BASE), patch.object(c, 'runtime'), \
                patch.object(sys, 'argv', ['gemini_calibration.py', '--prepare']), \
                patch.object(c.getpass, 'getpass', side_effect=AssertionError('KEY_READ')), \
                patch.object(httpx.AsyncClient, 'send', side_effect=AssertionError('API_CALL')), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.main(), 0)
            self.assertEqual(json.loads((Path(temp) / 'run/state.json').read_text()), c.prepared())

    def test_no_calls_before_hidden_prompt_and_cancel_keeps_prepared(self):
        cfg = c.config()
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp) / 'outputs/staging-gemini-economics-rc1'), patch.object(c, 'config', return_value=cfg), \
                patch.object(c, 'inherited', return_value=BASE), patch.object(c, 'runtime'), \
                patch.object(sys, 'argv', ['gemini_calibration.py']), patch.object(os, 'isatty', return_value=True), \
                patch.object(c.getpass, 'getpass', side_effect=KeyboardInterrupt), \
                patch.object(httpx.AsyncClient, 'send', side_effect=AssertionError('API_CALL')), contextlib.redirect_stdout(io.StringIO()):
            # Cross-profile lock directories stay inside the temporary root.
            for name in c.PROFILES:
                (Path(temp) / 'outputs' / name).mkdir(parents=True, exist_ok=True)
            self.assertEqual(c.main(), 2)
            self.assertEqual(json.loads((c.ROOT / 'run/state.json').read_text()), c.prepared())
            self.assertFalse((c.ROOT / 'run.lock').exists())

    def test_inaccessible_lock_directory_returns_fixed_code_before_key_read(self):
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), \
                patch.object(c.os, 'open', side_effect=PermissionError(SECRET)), \
                self.assertRaisesRegex(p.Stop, '^STAGING_LOCK_UNAVAILABLE$'):
            c.acquire_locks([])

    def test_existing_lock_remains_owned_and_cannot_be_stolen(self):
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp) / 'outputs/staging-gemini-economics-rc1'):
            for name in c.PROFILES:
                (c.ROOT.parent / name).mkdir(parents=True)
            existing = c.ROOT.parent / c.PROFILES[1] / 'run.lock'
            existing.touch()
            owned = []
            with self.assertRaisesRegex(p.Stop, '^STAGING_LOCK_UNAVAILABLE$'):
                c.acquire_locks(owned)
            self.assertEqual(owned, [c.ROOT / 'run.lock'])
            self.assertTrue(existing.exists())


class CalibrationTests(unittest.IsolatedAsyncioTestCase):
    async def batch(self, *, mode='PASS', cached_reported=True):
        cfg, calls, probe = c.config() | {'minimum_interval_seconds': 0}, [], None
        async def handler(request):
            nonlocal probe
            if request.url.path == '/__gemini_probe':
                return httpx.Response(200, json=probe)
            calls.append((str(request.url), request.content))
            if mode == 'TIMEOUT':
                raise httpx.ReadTimeout(SECRET, request=request)
            if mode == 'HTTP':
                return httpx.Response(403, text=SECRET + KEY)
            if request.url == p.COUNT:
                return httpx.Response(200, json={'totalTokens': 2500})
            is_proxy = request.url == p.GATEWAY
            stream = is_proxy or request.url == p.STREAM
            native = p.native_for_chat(request.content) if is_proxy else request.content
            if is_proxy:
                probe = {'chat_body': p.metadata(request.content), 'native_body': p.metadata(native),
                    'endpoint': 'STREAM_GENERATE_CONTENT', 'adapter_prepare_latency_ms': 2}
            prompt = 2501 if mode == 'COUNT_MISMATCH' else 2500
            text = '500|' + SECRET if mode == 'QUALITY' else p.EXPECTED
            data = fixture(text, prompt=prompt, cached=min(1000, len(calls) * 10))
            if not cached_reported:
                del data['usageMetadata']['cachedContentTokenCount']
            if stream:
                raw = wire(text, prompt=prompt, cached=min(1000, len(calls) * 10))
                if not cached_reported:
                    raw = b'data: ' + p.encode(data) + b'\n\n'
                return httpx.Response(200, stream=Chunks([raw[:19], raw[19:]]))
            return httpx.Response(200, json=data)
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(cfg, temp)
            state = c.prepared()
            try:
                async with ASYNC_CLIENT(transport=httpx.MockTransport(handler)) as client:
                    await c.collect(client, cfg, ledger, state, KEY)
            except p.Stop as exc:
                state['status'], state['stop_reason'] = 'STOPPED', str(exc)
            c.validate_state(state)
            c.report(state, ledger)
            for path in Path(temp).rglob('*'):
                if path.is_file():
                    self.assertNotIn(KEY, path.read_text())
                    self.assertNotIn(SECRET, path.read_text())
                    self.assertNotIn(p.EXPECTED, path.read_text())
            return state, calls, ledger

    async def test_exact_five_direct_then_three_alternating_stream_pairs(self):
        state, calls, ledger = await self.batch()
        self.assertEqual(state['status'], 'ACCOUNTING_COMPLETE')
        self.assertEqual(len(calls), 22)
        self.assertEqual(ledger.attempts, 22)
        self.assertEqual([url for url, _ in calls[1:10:2]], [p.GENERATE] * 5)
        self.assertEqual([url for url, _ in calls[11::2]], [p.STREAM, p.GATEWAY] * 3)
        self.assertEqual(len({body for _, body in calls[:10:2]}), 1)
        self.assertEqual(len({body for _, body in calls[1:10:2]}), 1)
        self.assertEqual(state['repeatability']['absolute_spread'], 0)
        self.assertIsNone(state['proof'])

    async def test_native_input_parity_can_pass_with_missing_cache_but_no_cost_claim(self):
        state, _, _ = await self.batch(cached_reported=False)
        self.assertEqual(state['status'], 'ACCOUNTING_COMPLETE')
        for row in state['records'][1::2]:
            self.assertIsNone(row['cachedContentTokenCount'])
            self.assertIsNone(row['provider_cost_estimate_usd'])

    async def test_count_timeout_is_not_retried_and_retains_reservation(self):
        state, calls, ledger = await self.batch(mode='TIMEOUT')
        self.assertEqual(state['stop_reason'], 'TIMEOUT')
        self.assertEqual(len(calls), 1)
        self.assertEqual(ledger.charged, Decimal('.001'))

    async def test_http_error_is_not_retried_and_does_not_log_error_body(self):
        import logging
        previous_disable = logging.root.manager.disable
        logging.disable(logging.NOTSET)
        try:
            with self.assertLogs('gemini-test', level='INFO') as captured:
                logging.getLogger('gemini-test').info('METADATA_ONLY_TEST')
                state, calls, _ = await self.batch(mode='HTTP')
        finally:
            logging.disable(previous_disable)
        self.assertEqual(state['stop_reason'], 'HTTP_ERROR')
        self.assertEqual(len(calls), 1)
        self.assertNotIn(SECRET, str(captured.output))
        self.assertNotIn(KEY, str(captured.output))

    async def test_generation_count_mismatch_stops_before_siriusx(self):
        state, calls, _ = await self.batch(mode='COUNT_MISMATCH')
        self.assertEqual(state['stop_reason'], 'ACCOUNTING_INCONSISTENT')
        self.assertEqual(len(calls), 2)

    async def test_quality_failure_stops_after_first_generation(self):
        state, calls, _ = await self.batch(mode='QUALITY')
        self.assertEqual(state['stop_reason'], 'QUALITY_FAIL')
        self.assertEqual(len(calls), 2)

    async def test_unknown_raw_body_never_reserves_or_dispatches(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('UNEXPECTED_CALL'))) as client:
                with self.assertRaises(p.Stop):
                    await c.observe(client, c.config(), ledger, KEY, order=1, operation='COUNT',
                        route='DIRECT', stream=False, chat=p.encode({'messages': [SECRET]}))
            self.assertEqual(ledger.attempts, 0)

    async def test_stopped_or_completed_journal_cannot_replay(self):
        state, _, _ = await self.batch()
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('UNEXPECTED_CALL'))) as client:
                with self.assertRaises(p.Stop):
                    await c.collect(client, c.config(), ledger, state, KEY)

    async def test_deduplication_cannot_run_before_calibration_or_with_unknown_overhead(self):
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('UNEXPECTED_CALL'))) as client:
                with self.assertRaisesRegex(p.Stop, '^CALIBRATION_NOT_PASSED$'):
                    await proof.collect(client, c.config(), ledger, c.prepared(), KEY, None)

    async def test_manual_four_call_dedup_pair_uses_frozen_core_and_never_repeats_calibration(self):
        from types import SimpleNamespace
        state, _, _ = await self.batch()
        cfg = c.config() | {'minimum_interval_seconds': 0, 'optimization_infrastructure_usd_per_second': '0', 'latency_penalty_usd_per_ms': '0'}
        pricing, caps = prices()
        providers = SimpleNamespace(original_route=lambda model: object(), pricing=lambda route: pricing, capabilities=lambda route: caps)
        calls, probe, last_input = [], None, None
        async def handler(request):
            nonlocal probe, last_input
            if request.url == p.PROBE:
                return httpx.Response(200, json=probe)
            calls.append(str(request.url))
            if request.url == p.COUNT:
                length = len(request.content)
                last_input = 7000 if length > 10000 else 200
                return httpx.Response(200, json={'totalTokens': last_input})
            if request.url == p.GATEWAY:
                native = p.native_for_chat(request.content)
                probe = {'chat_body': p.metadata(request.content), 'native_body': p.metadata(native),
                    'endpoint': 'STREAM_GENERATE_CONTENT', 'adapter_prepare_latency_ms': 2}
            return httpx.Response(200, stream=Chunks([wire(prompt=last_input)]))
        with TemporaryDirectory() as temp, patch.object(c, 'ROOT', Path(temp)), patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(cfg, temp)
            ledger.attempts = 22
            async with ASYNC_CLIENT(transport=httpx.MockTransport(handler)) as client:
                await proof.collect(client, cfg, ledger, state, KEY, providers)
            self.assertEqual(calls, [p.COUNT, p.STREAM, p.COUNT, p.GATEWAY])
            self.assertEqual(state['status'], 'PROOF_COMPLETE')
            self.assertEqual(ledger.attempts, 26)
            self.assertGreater(Decimal(state['proof']['net_saving_usd']), Decimal('.001'))
            c.report(state, ledger)
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('REPLAY'))) as client:
                with self.assertRaisesRegex(p.Stop, '^CALIBRATION_NOT_PASSED$'):
                    await proof.collect(client, cfg, ledger, state, KEY, providers)

    async def test_accounting_pass_does_not_override_missing_overhead_or_cache_gate(self):
        state, _, _ = await self.batch()
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(c.config(), temp)
            ledger.attempts = 22
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('UNEXPECTED_CALL'))) as client:
                with self.assertRaisesRegex(p.Stop, '^OVERHEAD_UNPRICED$'):
                    await proof.collect(client, c.config(), ledger, state, KEY, None)
        state, _, _ = await self.batch(cached_reported=False)
        cfg = c.config() | {'optimization_infrastructure_usd_per_second': '0', 'latency_penalty_usd_per_ms': '0'}
        with TemporaryDirectory() as temp, patch.object(c, 'inherited', return_value=BASE):
            ledger = c.Ledger(cfg, temp)
            ledger.attempts = 22
            async with ASYNC_CLIENT(transport=httpx.MockTransport(lambda r: self.fail('UNEXPECTED_CALL'))) as client:
                with self.assertRaisesRegex(p.Stop, '^CACHE_USAGE_UNREPORTED$'):
                    await proof.collect(client, cfg, ledger, state, KEY, None)


class DeduplicationTests(unittest.TestCase):
    def test_real_frozen_core_preserves_prefix_and_distinct_facts(self):
        pricing, capabilities = prices()
        result = prepare(pricing, capabilities, infrastructure_usd_per_second='0', latency_usd_per_ms='0')
        self.assertEqual(result.metadata['strategy'], 'DEDUPLICATE')
        self.assertEqual(result.metadata['quality'], 'PASS')
        self.assertEqual(result.metadata['removed_units'], 95)
        self.assertEqual(result.original_wire['messages'][0], result.optimized_wire['messages'][0])
        self.assertLess(len(p.native_for_chat(p.encode(result.optimized_wire))), len(p.native_for_chat(p.encode(result.original_wire))))
        self.assertNotIn('Atlas warehouse', json.dumps(result.metadata))

    def test_privacy_block_forbidden_route_and_unpriced_overhead_reject(self):
        pricing, capabilities = prices()
        for kwargs in ({'privacy_status': PrivacyStatus.BLOCKED}, {'route_allowed': False}):
            with self.assertRaises(p.Stop):
                prepare(pricing, capabilities, infrastructure_usd_per_second='0', latency_usd_per_ms='0', **kwargs)
        with self.assertRaisesRegex(p.Stop, '^OVERHEAD_UNPRICED$'):
            prepare(pricing, capabilities, infrastructure_usd_per_second=None, latency_usd_per_ms=None)

    def test_planner_never_sees_text_and_high_expense_cannot_choose_deduplication(self):
        import dedup_adapter as adapter
        from siriusx_optimizer.contracts import RequestFeatures
        original = adapter.plan_request
        def inspect(features, *args):
            self.assertIsInstance(features, RequestFeatures)
            self.assertNotIn('Atlas warehouse', json.dumps(features.to_dict()))
            return original(features, *args)
        with patch.object(adapter, 'plan_request', inspect):
            prepare(*prices(), infrastructure_usd_per_second='0', latency_usd_per_ms='0')
        with self.assertRaisesRegex(p.Stop, '^NET_VALUE_BELOW_MARGIN$'):
            prepare(*prices(), infrastructure_usd_per_second='10', latency_usd_per_ms='0')

    def test_canonical_checks_do_not_ignore_changed_numbers_negations_or_provenance(self):
        value = synthetic_request()
        before = canonical(value)
        for name, replacement in [('content', 'Atlas has 500 boxes'), ('source', 'MODEL_OUTPUT')]:
            changed = synthetic_request()
            changed['retrieved_documents'][0][name] = replacement
            self.assertNotEqual(canonical(changed), before)

    def result_rows(self):
        cfg = c.config() | {'optimization_infrastructure_usd_per_second': '0', 'latency_penalty_usd_per_ms': '0'}
        baseline = {'error': 'NONE', 'quality': 'PASS', **p.usage(fixture(prompt=7000, cached=0)),
            **p.prices(cfg, p.usage(fixture(prompt=7000, cached=0))), 'latency_ms': 100, 'ttft_ms': 50, 'adapter_prepare_latency_ms': 0}
        optimized = {'error': 'NONE', 'quality': 'PASS', **p.usage(fixture(prompt=200, cached=0)),
            **p.prices(cfg, p.usage(fixture(prompt=200, cached=0))), 'latency_ms': 105, 'ttft_ms': 55, 'adapter_prepare_latency_ms': 2}
        return cfg, baseline, optimized, {'preparation_latency_ms': 10}

    def test_observed_net_includes_thoughts_cache_overhead_and_latency_once(self):
        cfg, baseline, optimized, metadata = self.result_rows()
        cfg |= {'optimization_infrastructure_usd_per_second': '.001', 'latency_penalty_usd_per_ms': '.000001'}
        result = proof.summarize(baseline, optimized, metadata, cfg)
        self.assertEqual(Decimal(result['net_saving_usd']), Decimal('.0017') - Decimal('.000012') - Decimal('.000015'))
        self.assertEqual(result['ttft_difference_ms'], 15)
        self.assertFalse(result['production_optimization_enabled'])

    def test_negative_net_high_latency_low_quality_or_unknown_cache_reject(self):
        cfg, baseline, optimized, metadata = self.result_rows()
        for altered_cfg, altered in ((cfg | {'latency_penalty_usd_per_ms': '1'}, optimized),
                (cfg, optimized | {'latency_ms': 1000}), (cfg, optimized | {'quality': 'FAIL'}),
                (cfg, optimized | {'cachedContentTokenCount': None})):
            with self.assertRaises(p.Stop):
                proof.summarize(baseline, altered, metadata, altered_cfg)

    def test_huge_cached_discount_can_destroy_nominal_token_saving(self):
        cfg, baseline, optimized, metadata = self.result_rows()
        baseline |= p.prices(cfg, p.usage(fixture(prompt=7000, cached=7000)))
        baseline['cachedContentTokenCount'] = 7000
        with self.assertRaisesRegex(p.Stop, '^NET_VALUE_BELOW_MARGIN$'):
            proof.summarize(baseline, optimized, metadata, cfg)


if __name__ == '__main__':
    unittest.main()
