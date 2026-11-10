import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dashboard
import staging
from test_staging import SECRET, receipt


class DashboardTests(unittest.TestCase):
    def test_functional_and_economic_status_are_separate_closed_metadata(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "status.json"
            self.assertEqual(dashboard.diagnostic_status(path)["functional_staging_gate"], "BLOCKED")
            source = {"functional_staging_gate": "PASSED", "economic_accounting": "UNVERIFIED",
                      "economic_calibration": "BLOCKED_BY_PROVIDER_ACCOUNTING", "unserved": SECRET}
            path.write_text(json.dumps(source))
            result = dashboard.diagnostic_status(path)
            self.assertEqual(result["functional_staging_gate"], "PASSED")
            self.assertEqual(result["economic_accounting"], "UNVERIFIED")
            self.assertNotIn(SECRET, json.dumps(result))

    def test_invalid_status_cannot_leak_content_in_errors(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "status.json"
            for source in ({"functional_staging_gate": SECRET}, [SECRET], SECRET):
                path.write_text(json.dumps(source))
                with self.assertRaises(staging.StagingStop) as caught:
                    dashboard.diagnostic_status(path)
                self.assertNotIn(SECRET, str(caught.exception))

    def test_empty_dashboard_is_not_mock_provider_traffic(self):
        with TemporaryDirectory() as temporary:
            data = dashboard.dashboard_data(Path(temporary) / "missing.json")
        self.assertEqual(data["real_provider_requests"], 0)
        self.assertEqual(data["gate"], "NOT_PASSED")
    def test_valid_records_recompute_metrics(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "metrics.json"
            data = staging.summary([receipt()], "NO_OP_PARITY", "NONE")
            data["billing_basis"] = SECRET
            data["siriusx_provider_cost_usd"] = SECRET
            path.write_text(json.dumps(data))
            computed = dashboard.dashboard_data(path)
            self.assertNotIn(SECRET, json.dumps(computed))
            self.assertEqual(computed["real_provider_requests"], 1)
    def test_nested_fields_and_sensitive_labels_rejected(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "metrics.json"
            for mode in ("nested", "label", "extra", "phase"):
                data = staging.summary([receipt()], "NO_OP_PARITY", "NONE")
                if mode == "nested":
                    data["requests"][0]["messages"] = [{"content": SECRET}]
                elif mode == "label":
                    data["requests"][0]["reason_code"] = SECRET
                elif mode == "extra":
                    data["authorization"] = SECRET
                else:
                    data["phase"] = SECRET
                path.write_text(json.dumps(data))
                with self.assertRaises(staging.StagingStop) as caught:
                    dashboard.dashboard_data(path)
                self.assertNotIn(SECRET, str(caught.exception))
    def test_frontend_has_no_html_interpolation(self):
        js = (dashboard.ROOT / "dashboard/dashboard.js").read_text()
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("localStorage", js)
        self.assertNotIn("sessionStorage", js)
        self.assertIn("textContent", js)
        self.assertNotIn("MOCK_TEST_DATA", js)
    def test_http_assets_privacy_headers_and_no_arbitrary_paths(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                page = client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Metadata only", page.text)
                self.assertEqual(page.headers["cache-control"], "no-store")
                self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
                self.assertEqual(client.get("/dashboard.js").status_code, 200)
                for url in ("/config.json", "/../config.json", "/run/requests.jsonl", "/" + SECRET):
                    response = client.get(url)
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn(SECRET, response.text)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


if __name__ == "__main__":
    unittest.main()
