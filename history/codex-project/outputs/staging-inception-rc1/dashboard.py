# ruff: noqa: BLE001 -- Closed metadata guards return fixed errors without payload details.
"""Separate loopback-only staging dashboard. No request execution or credentials."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from staging import Receipt, StagingStop, metadata, summary

ROOT = Path(__file__).resolve().parent
PHASES = {"AWAITING_STAGING_CREDENTIAL", "NO_OP_PARITY", "CACHE_MEASUREMENT", "OPTIMIZATION_PHASE_BLOCKED"}
REASONS = {"STAGING_KEY_REQUIRED", "RC1_DEDUPE_ADAPTER_NOT_CONFIGURED", "NONE", "HTTP_ERROR", "TIMEOUT", "NETWORK_ERROR",
           "USAGE_INVALID", "STREAM_INVALID", "QUALITY_FAIL", "CAP_REACHED", "PARITY_FAIL", "HARNESS_FAILED"}


def dashboard_data(path=ROOT / "run/metrics.json"):
    if not path.exists():
        return summary([], "AWAITING_STAGING_CREDENTIAL", "STAGING_KEY_REQUIRED")
    failed = False
    try:
        if path.stat().st_size > 2_000_000:
            raise ValueError()
        data = json.loads(path.read_text(encoding="utf-8"))
        if set(data) != set(summary([], "AWAITING_STAGING_CREDENTIAL", "STAGING_KEY_REQUIRED")):
            raise ValueError()
        if data["phase"] not in PHASES or data["stop_reason"] not in REASONS or data["gate"] != "NOT_PASSED":
            raise ValueError()
        if type(data["requests"]) is not list or len(data["requests"]) > 100:
            raise ValueError()
        records = [Receipt(**record) for record in data["requests"]]
        for record in records:
            metadata(record)
        # Recompute instead of serving arbitrary top-level strings or metrics.
        return summary(records, data["phase"], data["stop_reason"])
    except Exception:
        failed = True
    if failed:
        raise StagingStop("HARNESS_FAILED") from None


def diagnostic_status(path=ROOT / "run/completion-verified/conclusions.json"):
    """Expose only closed status labels, separately from the economic gate."""
    fields = {"functional_staging_gate": {"PASSED", "BLOCKED"},
              "economic_accounting": {"UNVERIFIED"},
              "economic_calibration": {"BLOCKED_BY_PROVIDER_ACCOUNTING"}}
    if not path.exists():
        return {"functional_staging_gate": "BLOCKED", "economic_accounting": "UNVERIFIED",
                "economic_calibration": "BLOCKED_BY_PROVIDER_ACCOUNTING"}
    try:
        if path.stat().st_size > 20000:
            raise ValueError()
        source = json.loads(path.read_text(encoding="utf-8"))
        if type(source) is not dict:
            raise ValueError()
        result = {key: source[key] for key in fields}
        if any(type(value) is not str or value not in fields[key] for key, value in result.items()):
            raise ValueError()
        return result
    except Exception:
        raise StagingStop("HARNESS_FAILED") from None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.send_response(code)
        self.send_header("content-type", "text/plain; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(b"Staging dashboard request unavailable")

    def do_GET(self):
        body, mime = None, None
        if self.path in {"/", "/dashboard.js", "/dashboard.css"}:
            name = "index.html" if self.path == "/" else self.path[1:]
            body = (ROOT / "dashboard" / name).read_bytes()
            mime = {"index.html": "text/html", "dashboard.js": "text/javascript", "dashboard.css": "text/css"}[name]
        elif self.path == "/metrics.json":
            try:
                body = json.dumps(dashboard_data(), allow_nan=False).encode("utf-8")
                mime = "application/json"
            except Exception:
                self.send_error(503)
                return
        elif self.path == "/status.json":
            try:
                body = json.dumps(diagnostic_status(), allow_nan=False).encode("utf-8")
                mime = "application/json"
            except Exception:
                self.send_error(503)
                return
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("content-type", mime + "; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("referrer-policy", "no-referrer")
        self.send_header("content-security-policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("Metadata dashboard: http://127.0.0.1:8184 (loopback only)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8184), Handler).serve_forever()
