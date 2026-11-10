"""Calibration mode is observational only; all requests use TEST DATA."""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import contextlib
import io
import json
import sys
import unittest
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import staging as s
import test_staging as fixtures


class CalibrationCollectionTests(unittest.TestCase):
    def test_original_strict_input_parity_remains_a_stop(self):
        a = fixtures.receipt(route="DIRECT", strategy="DIRECT", reason_code="DIRECT_BASELINE", input_tokens=2272)
        b = fixtures.receipt(input_tokens=2312)
        with self.assertRaises(s.StagingStop) as caught:
            s.compare_input_usage(a, b, collect_calibration=False)
        self.assertEqual(str(caught.exception), "PARITY_FAIL")

    def test_collection_records_variability_without_gate_approval(self):
        a = fixtures.receipt(route="DIRECT", strategy="DIRECT", reason_code="DIRECT_BASELINE", input_tokens=2272)
        b = fixtures.receipt(input_tokens=2312)
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            s.compare_input_usage(a, b, collect_calibration=True)
        observation = json.loads(captured.getvalue())
        self.assertEqual(observation["economic_calibration"], "UNVERIFIED")
        self.assertEqual(s.summary([a, b], "NO_OP_PARITY", "NONE")["input_tokens_avoided"], 0)

    def test_invalid_metadata_is_rejected_in_collection_mode(self):
        with self.assertRaises(s.StagingStop):
            s.compare_input_usage(fixtures.receipt(), {"content": fixtures.SECRET}, collect_calibration=True)

    def test_complete_collection_with_variable_input_counts_stays_unpassed(self):
        fixtures.RequestTests().test_whole_run_order_caps_and_final_request_gate(
            collect_calibration=True, usage_variation=True)

    def test_collection_requires_room_for_all_36_attempts(self):
        config = s.load_config()
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            self.assertEqual(s.observation_admission(config, ledger), Decimal("0.1214208"))
            ledger.attempts = 65
            with self.assertRaises(s.StagingStop):
                s.observation_admission(config, ledger)
            ledger.attempts, ledger.charged = 34, Decimal("0.90")
            with self.assertRaises(s.StagingStop):
                s.observation_admission(config, ledger)

    def test_body_mutation_is_a_hard_stop_even_in_collection_mode(self):
        calls = []
        def mutate(request):
            if request.method == "POST":
                request._content = b'{"TEST_DATA_MUTATION":true}'
        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            calls.append(1)
            return httpx.Response(200, json=fixtures.response())
        client = httpx.Client(transport=httpx.MockTransport(handler), event_hooks={"request": [mutate]})
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            captured = io.StringIO()
            with patch.object(s.httpx, "Client", return_value=client), patch.object(s, "write_report") as report, \
                 contextlib.redirect_stdout(captured):
                result = s.run(fixtures.KEY, output=output, collect_calibration=True)
            self.assertEqual(result, 2)
            self.assertEqual(calls, [])
            self.assertEqual(report.call_args.args[0]["stop_reason"], "PARITY_FAIL")
            status = json.loads((output / "calibration-status.json").read_text())
            self.assertEqual(status["outgoing_body_checks_passed"], 0)
            self.assertFalse(status["optimization_enabled"])
            for file in output.iterdir():
                self.assertNotIn(fixtures.KEY, file.read_text())
                self.assertNotIn("TEST_DATA_MUTATION", file.read_text())


if __name__ == "__main__":
    unittest.main()
