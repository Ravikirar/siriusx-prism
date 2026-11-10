"""TEST DATA prices and mock usages. Never report these as a live saving."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calibration as c
import deterministic_adapter as adapter
import economic_proof as proof
from siriusx_optimizer.contracts import (
    ProviderCapabilities,
    ProviderPricing,
    RequestFeatures,
)
from siriusx_optimizer.enums import PrivacyStatus


def prices():
    p = ProviderPricing(provider='OPENAI', model=c.MODEL, input_cost_per_million=.4,
        cached_input_cost_per_million=.1, output_cost_per_million=1.6)
    caps = ProviderCapabilities(provider='OPENAI', model=c.MODEL, supports_prompt_cache=True,
        supports_native_compaction=False, supports_streaming=True, supports_tools=True,
        supports_vision=False, context_window=16384, cache_minimum_tokens=1024, cache_requires_exact_prefix=True)
    return p, caps


class AdapterTests(unittest.TestCase):
    def test_exact_full_unit_dedupe_preserves_prefix_and_original_query(self):
        original = adapter.synthetic_request()
        saved = json.dumps(original)
        with patch.object(adapter, 'plan_request', wraps=adapter.plan_request) as planner:
            result = adapter.prepare(*prices(), infrastructure_usd_per_second='0', latency_usd_per_ms='0')
        self.assertIs(type(planner.call_args.args[0]), RequestFeatures)
        self.assertEqual(json.dumps(original), saved)
        self.assertEqual(result.original_wire['messages'][0], result.optimized_wire['messages'][0])
        self.assertEqual(result.metadata['removed_units'], 47)
        self.assertNotIn('retrieved_documents', result.original_wire)
        self.assertNotIn('content', result.metadata)
        self.assertNotIn('Atlas', json.dumps(result.metadata))
        self.assertEqual(result.metadata['quality'], 'PASS')
        self.assertLessEqual(len(json.dumps(result.original_wire, separators=(',', ':')).encode()), 12000)

    def test_privacy_block_and_forbidden_route_cannot_make_a_transformed_request(self):
        for values in ({'privacy_status': PrivacyStatus.BLOCKED}, {'route_allowed': False}):
            with self.assertRaises(c.Stop):
                adapter.prepare(*prices(), infrastructure_usd_per_second='0', latency_usd_per_ms='0', **values)

    def test_unknown_overhead_and_negative_expected_net_disable_optimization(self):
        for infra, latency in [(None, '0'), ('0', None), ('100', '0'), ('0', '1')]:
            with self.assertRaises(c.Stop):
                adapter.prepare(*prices(), infrastructure_usd_per_second=infra, latency_usd_per_ms=latency)

    def test_numerical_or_provenance_change_is_not_exact_deduplication(self):
        original = adapter.synthetic_request()
        changed = adapter.synthetic_request()
        changed['retrieved_documents'] = changed['retrieved_documents'][:1]
        changed['retrieved_documents'][0]['content'] = changed['retrieved_documents'][0]['content'].replace('50', '500')
        self.assertNotEqual(adapter.canonical(original), adapter.canonical(changed))
        changed = adapter.synthetic_request()
        changed['retrieved_documents'][0]['source'] = 'UNSUPPORTED_SOURCE'
        self.assertNotEqual(adapter.canonical(original), adapter.canonical(changed))

    def test_quality_unknown_is_not_promoted_to_pass(self):
        from siriusx_optimizer.evaluation import evaluate_representation
        unknown = evaluate_representation('a', 'b')
        with patch.object(adapter, 'evaluate_representation', return_value=unknown), self.assertRaises(c.Stop):
            adapter.prepare(*prices(), infrastructure_usd_per_second='0', latency_usd_per_ms='0')

    def test_net_value_includes_cache_output_overhead_and_latency_once(self):
        baseline = {'error': 'NONE', 'quality': 'PASS', 'prompt_tokens': 5000,
                    'usage_priced_cost_usd': '.002008', 'latency_ms': 1000, 'ttft_ms': None}
        optimized = baseline | {'prompt_tokens': 300, 'usage_priced_cost_usd': '.000128', 'latency_ms': 1005}
        meta = {'integration': 'EXTERNAL_SYNTHETIC_RAG_ADAPTER_FROZEN_CORE', 'local_infrastructure_estimate_usd': '.00001',
                'gateway_prepare_latency_ms': 2, 'preparation_latency_ms': 10}
        result = proof.summarize(baseline, optimized, meta, '.001', '.000001')
        self.assertEqual(result['net_saving_at_configured_rates_usd'], '0.001853')
        self.assertEqual(result['billing_reconciliation'], 'UNVERIFIED')
        with self.assertRaises(c.Stop):
            proof.summarize(baseline | {'usage_priced_cost_usd': '.0001'}, optimized, meta, '.001', '.000001')

    def test_latency_limit_and_quality_failure_reject_measured_pair(self):
        baseline = {'error': 'NONE', 'quality': 'PASS', 'prompt_tokens': 5000,
                    'usage_priced_cost_usd': '.002', 'latency_ms': 1000, 'ttft_ms': None}
        optimized = baseline | {'prompt_tokens': 200, 'usage_priced_cost_usd': '.0001', 'latency_ms': 2000}
        meta = {'integration': 'EXTERNAL_SYNTHETIC_RAG_ADAPTER_FROZEN_CORE', 'local_infrastructure_estimate_usd': '0',
                'gateway_prepare_latency_ms': 2, 'preparation_latency_ms': 1}
        for change in ({}, {'latency_ms': 1000, 'quality': 'FAIL'}):
            with self.assertRaises(c.Stop):
                proof.summarize(baseline, optimized | change, meta, '0', '0')


if __name__ == '__main__':
    unittest.main()
