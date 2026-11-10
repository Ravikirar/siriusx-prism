"""Offline regressions for the authorized bounded completion path."""
import contextlib
import io
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checkpoint_investigation as ci
import finish_staging as finish
import g_stream_investigation as g
import staging as s
import test_staging as f
from test_stream_trace import TRIAL, Segments, wire


class FinishTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, errors, reply=None):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = s.load_config() | {"minimum_request_interval_seconds": 0}
            ci.atomic_json(root / "attempts.json", [])
            ledger = s.SpendLedger(config, root / "ledger.json")
            calls = []

            async def handler(request):
                calls.append(1)
                error = errors[min(len(calls) - 1, len(errors) - 1)]
                if error == "NETWORK_ERROR":
                    raise httpx.ReadError(f.SECRET)
                if type(error) is int:
                    return httpx.Response(error)
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Segments([wire(reply)]))

            output = io.StringIO()
            with patch.object(finish, "ROOT", root), contextlib.redirect_stdout(output):
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    result = await finish.observe_bounded(client, config, ledger, g.PLAN[0], TRIAL, f.KEY, 1)
            entries = ci.read_json(root / "attempts.json")
            for path in root.iterdir():
                if path.is_file():
                    self.assertNotIn(f.KEY, path.read_text())
                    self.assertNotIn(f.SECRET, path.read_text())
            self.assertNotIn(f.KEY, output.getvalue())
            self.assertNotIn(f.SECRET, output.getvalue())
            return result, len(calls), ledger, entries

    async def test_transient_retry_preserves_failed_reservation(self):
        result, calls, ledger, entries = await self.exercise(["NETWORK_ERROR", "NONE"])
        self.assertEqual(result["error"], "NONE")
        self.assertEqual(calls, 2)
        self.assertEqual(ledger.attempts, 2)
        self.assertEqual(ledger.charged, Decimal("0.00338355"))
        self.assertEqual([e["attempt_for_step"] for e in entries], [1, 2])
        self.assertEqual(entries[0]["record"]["error"], "NETWORK_ERROR")

    async def test_retry_is_bounded_at_two_attempts(self):
        result, calls, ledger, entries = await self.exercise(["NETWORK_ERROR"])
        self.assertEqual(result["error"], "NETWORK_ERROR")
        self.assertEqual(calls, 2)
        self.assertEqual(ledger.charged, Decimal("0.0067456"))
        self.assertEqual(len(entries), 2)

    async def test_privacy_http_rejection_and_quality_failure_are_not_retried(self):
        for errors, reply in (([403], None), ([401], None), (["NONE"], "TEST_DATA_WRONG_REPLY")):
            result, calls, ledger, entries = await self.exercise(errors, reply)
            self.assertEqual(calls, 1)
            self.assertNotEqual(result["error"], "NONE")
            self.assertEqual(ledger.attempts, 1)
            self.assertEqual(len(entries), 1)

    async def test_only_transient_server_status_may_retry(self):
        result, calls, _ledger, entries = await self.exercise([503, "NONE"])
        self.assertEqual(result["error"], "NONE")
        self.assertEqual(calls, 2)
        bad = json.loads(json.dumps(entries))
        bad[0]["transport_stage_offsets_ms"]["authorization"] = f.SECRET
        with self.assertRaises(s.StagingStop) as caught:
            finish.validate_attempts(bad)
        self.assertNotIn(f.SECRET, str(caught.exception))
