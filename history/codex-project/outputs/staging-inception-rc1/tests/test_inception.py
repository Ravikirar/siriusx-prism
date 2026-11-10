"""Inception contract regression checks. Credentials and responses are TEST DATA."""
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal
from unittest.mock import patch
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import staging as s
from corpus import CORPUS
import test_staging as fixtures
import httpx

SECRET = fixtures.SECRET


class InceptionTests(unittest.TestCase):
    def test_native_usage_shape_and_cached_discount(self):
        data = {"usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                          "cached_input_tokens": 80, "reasoning_tokens": 4}}
        self.assertEqual(s.checked_usage(data), (100, 80, 10))
        self.assertEqual(s.provider_cost(s.load_config(), *s.checked_usage(data)), Decimal("0.0000131"))

    def test_nested_reasoning_is_a_subset_not_an_extra_charge(self):
        data = {"usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                          "prompt_tokens_details": {"cached_tokens": 80},
                          "completion_tokens_details": {"reasoning_tokens": 4}}}
        self.assertEqual(s.checked_usage(data), (100, 80, 10))

    def test_equivalent_shapes_agree_and_conflicts_stop(self):
        count = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                 "cached_input_tokens": 80, "prompt_tokens_details": {"cached_tokens": 80},
                 "reasoning_tokens": 4, "completion_tokens_details": {"reasoning_tokens": 4}}
        self.assertEqual(s.checked_usage({"usage": count}), (100, 80, 10))
        for field, value in (("cached_input_tokens", 81), ("cached_input_tokens", True),
                             ("reasoning_tokens", 5), ("reasoning_tokens", True),
                             ("prompt_tokens_details", None), ("completion_tokens_details", {})):
            with self.assertRaises(s.StagingStop):
                s.checked_usage({"usage": count | {field: value}})

    def test_missing_or_invalid_cache_and_reasoning_are_not_zero(self):
        base = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}
        for extra in ({}, {"cached_input_tokens": None}, {"cached_input_tokens": -1},
                      {"cached_input_tokens": 101}, {"cached_input_tokens": SECRET},
                      {"cached_input_tokens": 0, "reasoning_tokens": 11},
                      {"cached_input_tokens": 0, "reasoning_tokens": -1}):
            with self.assertRaises(s.StagingStop) as caught:
                s.checked_usage({"usage": base | extra})
            self.assertEqual(str(caught.exception), "USAGE_INVALID")
            self.assertNotIn(SECRET, str(caught.exception))

    def test_unsupported_modes_and_uncapped_aliases_never_admitted(self):
        payload = CORPUS[0].payload(s.MODEL, stream=True)
        changes = ({"diffusing": True}, {"reasoning_effort": "high"}, {"temperature": 0},
                   {"store": True}, {"max_tokens": 65536}, {"extra_body": {"max_tokens": 65536}},
                   {"stream_options": {"include_usage": False}}, {"max_completion_tokens": 129})
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(s.load_config(), Path(temporary) / "ledger.json")
            for change in changes:
                with self.assertRaises(s.StagingStop):
                    ledger.reserve(payload | change)
            self.assertEqual(ledger.attempts, 0)

    def test_native_shape_works_through_response_path(self):
        data = fixtures.response() | {"usage": {"prompt_tokens": 50, "completion_tokens": 1,
                                     "total_tokens": 51, "cached_input_tokens": 40, "reasoning_tokens": 0}}
        record = fixtures.RequestTests().invoke(lambda req: httpx.Response(200, json=data))
        self.assertEqual(record.cached_tokens, 40)
        self.assertEqual(record.provider_cost_usd, "0.00000355")

    def test_profile_has_independent_ledger_and_fixed_route(self):
        config = s.load_config()
        self.assertEqual(config["provider"], "INCEPTION")
        self.assertEqual(config["model"], "mercury-2.5")
        self.assertEqual(config["endpoint"], "https://api.inceptionlabs.ai/v1/chat/completions")
        self.assertEqual(config["gateway_url"], "http://127.0.0.1:8183/v1/chat/completions")
        self.assertEqual(config["minimum_request_interval_seconds"], 10)
        reserve = s.provider_cost(config, 16384, 0, 128)
        self.assertEqual(reserve * 36, Decimal("0.1214208"))
        self.assertLess(36 * (16384 + 128), 600_000)
        self.assertNotEqual(s.ROOT.name, "staging-rc1")
        registry = json.loads((s.ROOT / "registry.json").read_text())
        self.assertEqual(len(registry["providers"]), 1)

    def test_previous_budget_is_inherited_and_not_released(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            with patch.object(s, "inherited_budget", return_value=(1, Decimal("0.0067584"))):
                ledger = s.initialize_ledger(s.load_config(), output)
                self.assertEqual(ledger.attempts, 1)
                self.assertEqual(ledger.charged, Decimal("0.0067584"))
                ledger.reserve(CORPUS[0].payload(s.MODEL))
                restarted = s.initialize_ledger(s.load_config(), output)
                self.assertEqual(restarted.attempts, 2)
                self.assertGreater(restarted.charged, Decimal("0.0067584"))

    def test_prior_budget_regression_is_rejected(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            ledger = s.SpendLedger(s.load_config(), output / "spend-ledger.json")
            ledger._save()
            with patch.object(s, "inherited_budget", return_value=(1, Decimal("0.0067584"))):
                with self.assertRaises(s.StagingStop):
                    s.initialize_ledger(s.load_config(), output)


if __name__ == "__main__":
    unittest.main()
