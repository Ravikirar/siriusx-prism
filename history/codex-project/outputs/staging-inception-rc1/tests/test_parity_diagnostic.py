"""All diagnostics, keys and provider responses in these tests are TEST DATA."""
from dataclasses import replace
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
import parity_diagnostic as p
import staging as s
import test_staging as fixtures


def records(direct=(2272, 2272, 2272), gateway=(2312, 2312, 2312)):
    result = []
    for a, b in zip(direct, gateway):
        result.extend((fixtures.receipt(case="B", route="DIRECT", strategy="DIRECT",
                                       reason_code="DIRECT_BASELINE", input_tokens=a),
                       fixtures.receipt(case="B", input_tokens=b)))
    return result


class DiagnosticTests(unittest.TestCase):
    def test_route_correlated_difference_is_not_a_gateway_root_cause_claim(self):
        self.assertEqual(p.classify(records()), "ROUTE_CORRELATED_INPUT_USAGE")

    def test_variation_within_direct_route_detected(self):
        self.assertEqual(p.classify(records(direct=(2272, 2312, 2272))), "INPUT_USAGE_VARIES_WITHIN_ROUTE")

    def test_variation_within_gateway_route_detected(self):
        self.assertEqual(p.classify(records(gateway=(2312, 2313, 2312))), "INPUT_USAGE_VARIES_WITHIN_ROUTE")

    def test_equal_sample_does_not_clear_prior_gate(self):
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(s.load_config(), Path(temporary) / "ledger.json")
            report = p.diagnostic_report(records(gateway=(2272,) * 3), ledger, "NONE", [True] * 6)
        self.assertEqual(report["classification"], "MISMATCH_NOT_REPRODUCED")
        self.assertFalse(report["parity_gate_cleared"])
        self.assertEqual(report["gate"], "NOT_PASSED")
        self.assertFalse(report["optimizer_saving_claimed"])

    def test_partial_or_failed_samples_are_incomplete(self):
        for sample in ([], records()[:5], [replace(r, evaluator_result="FAIL") for r in records()],
                       [replace(r, case="A") for r in records()], list(reversed(records()))):
            self.assertEqual(p.classify(sample), "INCOMPLETE_DIAGNOSTIC")

    def test_untrusted_diagnostics_and_unicode_labels_are_rejected(self):
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(s.load_config(), Path(temporary) / "ledger.json")
            for sample, reason, checks in (([replace(fixtures.receipt(), reason_code=fixtures.SECRET)], "NONE", []),
                                          (records(), fixtures.SECRET, []), (records(), "NONE", [fixtures.SECRET])):
                with self.assertRaises(s.StagingStop) as caught:
                    p.diagnostic_report(sample, ledger, reason, checks)
                self.assertNotIn(fixtures.SECRET, str(caught.exception))

    def test_six_call_pre_admission_checks_attempt_and_money_caps(self):
        config = s.load_config()
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            self.assertEqual(p.admission(config, ledger), Decimal("0.0202368"))
            ledger.attempts = 95
            with self.assertRaises(s.StagingStop):
                p.admission(config, ledger)
            ledger.attempts, ledger.charged = 14, Decimal("0.99")
            with self.assertRaises(s.StagingStop):
                p.admission(config, ledger)

    def mock_run(self, *, failure=None, direct_count=2272, gateway_count=2312):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            budget, diagnostic = root / "run", root / "diagnostics"
            budget.mkdir()
            # Preserve earlier metrics and staging report: diagnostics have
            # their own receipts, while sharing the spend ledger.
            metrics = budget / "metrics.json"
            metrics.write_text('{"prior":true}')
            calls = []
            def handler(request):
                if request.method == "GET":
                    return httpx.Response(200, json={"version": "0.1.0-rc.1"})
                calls.append(request)
                if failure:
                    return httpx.Response(401, json={"error": fixtures.SECRET},
                                          headers={"set-cookie": "fixture=" + fixtures.KEY})
                inputs = direct_count if str(request.url) == s.PROVIDER_ENDPOINT else gateway_count
                return httpx.Response(200, json=fixtures.response("READY", counts=fixtures.usage(inputs=inputs)))
            original_client = httpx.Client
            def client_factory(**kwargs):
                return original_client(transport=httpx.MockTransport(handler), **kwargs)
            captured = io.StringIO()
            with patch.object(p.httpx, "Client", side_effect=client_factory), patch.object(p, "sleep") as pacing, \
                 patch.object(s, "inherited_budget", return_value=(1, Decimal("0.0067584"))), \
                 contextlib.redirect_stdout(captured):
                result = p.run(fixtures.KEY, budget_output=budget, diagnostic_root=diagnostic)
            report_file = next(diagnostic.glob("*/diagnostic.json"))
            report = json.loads(report_file.read_text())
            self.assertEqual(result, 2)
            self.assertEqual(metrics.read_text(), '{"prior":true}')
            for file in root.rglob("*.json*"):
                self.assertNotIn(fixtures.KEY, file.read_text())
                self.assertNotIn(fixtures.SECRET, file.read_text())
                self.assertNotIn("Synthetic reference material", file.read_text())
            self.assertNotIn(fixtures.KEY, captured.getvalue())
            self.assertNotIn(fixtures.SECRET, captured.getvalue())
            self.assertTrue(all("authorization" not in request.headers for request in calls))
            ledger = s.SpendLedger(s.load_config(), budget / "spend-ledger.json")
            return report, calls, pacing.call_count, ledger

    def test_six_real_paths_alternate_identical_bodies_and_share_budget(self):
        report, calls, waits, ledger = self.mock_run()
        self.assertEqual(len(calls), 6)
        self.assertEqual([str(c.url) for c in calls], [s.PROVIDER_ENDPOINT, s.GATEWAY_ENDPOINT] * 3)
        self.assertTrue(all(c.content == calls[0].content for c in calls))
        self.assertTrue(all(c.headers["accept"] == "application/json" for c in calls))
        self.assertEqual(waits, 5)
        self.assertEqual(ledger.attempts, 7)
        self.assertGreater(ledger.charged, Decimal("0.0067584"))
        self.assertEqual(report["classification"], "ROUTE_CORRELATED_INPUT_USAGE")
        self.assertEqual(report["request_byte_checks"], 6)
        self.assertTrue(report["outgoing_request_bytes_match_synthetic_reference"])

    def test_failed_http_stops_without_retry_and_keeps_reservation(self):
        report, calls, waits, ledger = self.mock_run(failure=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(waits, 0)
        self.assertEqual(report["classification"], "INCOMPLETE_DIAGNOSTIC")
        self.assertEqual(report["stop_reason"], "HTTP_ERROR")
        self.assertEqual(ledger.attempts, 2)
        self.assertEqual(ledger.charged, Decimal("0.0101312"))

    def test_live_count_match_still_returns_not_passed(self):
        report, _, _, _ = self.mock_run(gateway_count=2272)
        self.assertEqual(report["classification"], "MISMATCH_NOT_REPRODUCED")
        self.assertEqual(report["gate"], "NOT_PASSED")


if __name__ == "__main__":
    unittest.main()
