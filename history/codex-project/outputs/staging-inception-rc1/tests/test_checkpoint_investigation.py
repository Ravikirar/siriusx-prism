"""Offline synthetic-only checkpoint, privacy and cancellation regressions."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from decimal import Decimal
import asyncio
import contextlib
import io
import json
import sys
import unittest
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checkpoint_investigation as ci
import authorized_network_runner as nr
import staging as s
import test_staging as f


def baseline(count=14):
    return [replace(f.receipt(case=item["case"], route=item["route"], input_tokens=2331),
                    strategy="DIRECT" if item["route"] == "DIRECT" else "NO_OP",
                    reason_code="DIRECT_BASELINE" if item["route"] == "DIRECT" else "NO_MEANINGFUL_SAVING")
            for item in ci.schedule()[:count]]


def seed(profile, count=14):
    prior = baseline(count)
    config = s.load_config()
    checkpoint = {"kind": "SYNTHETIC_CHECKPOINT_INVESTIGATION", "prior_successes": [s.metadata(r) for r in prior],
                  "original_provider_diagnostic_timeout": s.metadata(f.receipt(case="F", route="DIRECT", error="TIMEOUT",
                      evaluator_result="UNKNOWN", input_tokens=None, cached_tokens=None, completion_tokens=None,
                      provider_cost_usd=None, http_status=None)),
                  "original_timeout_run_direct_B": 2265, "six_call_direct_B": [2312, 2355, 2302],
                  "six_call_siriusx_B": [2331, 2272, 2331], "plan": ci.remaining_plan(prior),
                  "cache_trial": "00000000-0000-4000-8000-000000000001", "initial_attempts": 55,
                  "initial_charged_or_reserved_usd": "0.01788165", "maximum_new_reserved_usd": "0.0775744"}
    state = {"status": "READY", "next_step": 0, "stop_reason": "NONE", "observations": [],
             "expected_attempts": 55, "expected_charged_or_reserved_usd": "0.01788165"}
    root = profile / "run/checkpoint-investigation"
    ci.atomic_json(root / "checkpoint.json", checkpoint)
    ci.atomic_json(root / "state.json", state)
    ledger = s.SpendLedger(config, profile / "run/spend-ledger.json")
    ledger.attempts, ledger.charged = 55, Decimal("0.01788165")
    ledger._save()
    return root, config, checkpoint, state


class Fragments(httpx.AsyncByteStream):
    def __init__(self, data, *, slow=False):
        self.data, self.slow, self.closed = data, slow, False
    async def __aiter__(self):
        for n in range(len(self.data)):
            if self.slow:
                await asyncio.sleep(0.006)
            yield self.data[n:n+1]
    async def aclose(self):
        self.closed = True


def mock_response(request):
    payload = json.loads(request.content)
    case = next((c for c in s.CORPUS if c.payload(s.MODEL, stream=payload["stream"]) == payload), None)
    text = '{"amount":50}' if case and case.structured else case.expected if case else "READY"
    tools = [{"function": {"name": "synthetic_lookup", "arguments": '{"amount":50}'}}] if case and case.force_tool else []
    counts = f.usage(inputs=2340 if case and case.code == "B" else 50, completions=5)
    counts["completion_tokens_details"] = {"reasoning_tokens": 0}
    if payload["stream"]:
        delta = {"tool_calls": [{"index": 0, "function": tools[0]["function"]}]} if tools else {"content": text}
        data = [{"model": s.MODEL, "choices": [{"delta": delta}]}, {"model": s.MODEL, "choices": [], "usage": counts}]
        wire = ("".join("data: " + json.dumps(part, ensure_ascii=False) + "\r\n\r\n" for part in data) + "data: [DONE]\n\n").encode()
        return httpx.Response(200, stream=Fragments(wire))
    return httpx.Response(200, json=f.response(text, counts=counts, tool_calls=tools) | {"TEST_DATA_ignored": f.SECRET})


class CheckpointTests(unittest.IsolatedAsyncioTestCase):
    def test_only_failed_F_is_explicitly_repeated_and_all_successes_retained(self):
        plan = ci.remaining_plan(baseline())
        self.assertEqual(len(plan), 23)
        self.assertEqual(plan[:2], [ci.step("F", "DIRECT", diagnostic=True), ci.step("F", "SIRIUSX", diagnostic=True)])
        done = {(r.case, r.route, r.stream) for r in baseline()}
        self.assertFalse(any((i["case"], i["route"], i["stream"]) in done for i in plan[2:]))
        self.assertEqual(len(ci.remaining_plan(baseline(6))), 30)
        self.assertEqual(sum(i["stream"] for i in plan), 14)

    def test_spread_and_inside_range_are_not_offsets_or_normalization(self):
        result = ci.variance([2312, 2355, 2302], [2331, 2272, 2331])
        self.assertEqual(result["direct"]["minimum"], 2302)
        self.assertEqual(result["direct"]["maximum"], 2355)
        self.assertEqual(result["direct"]["median"], 2312)
        self.assertEqual(result["direct"]["absolute_spread"], 53)
        self.assertEqual(result["siriusx_samples_outside_direct_range"], 1)
        self.assertFalse(result["all_siriusx_values_inside_direct_range"])
        result = ci.variance([2312, 2355, 2302, 2265, 2331], [2331, 2272, 2331, 2340])
        self.assertTrue(result["all_siriusx_values_inside_direct_range"])
        self.assertEqual(result["direct"]["absolute_spread"], 90)

    async def exercise(self, profile, root, config, handler):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        config = config | {"minimum_request_interval_seconds": 0}
        captured = io.StringIO()
        with patch.object(s, "ROOT", profile), patch.object(s, "load_config", return_value=config), \
             patch.object(s, "verify_release"), patch.object(s, "inherited_budget", return_value=(1, Decimal("0.0067584"))), \
             patch.object(ci.httpx, "AsyncClient", return_value=client), contextlib.redirect_stdout(captured):
            result = await ci.run(f.KEY, root)
        self.assertNotIn(f.KEY, captured.getvalue())
        self.assertNotIn(f.SECRET, captured.getvalue())
        for path in profile.rglob("*"):
            if path.is_file():
                data = path.read_text(encoding="utf-8")
                self.assertNotIn(f.KEY, data)
                self.assertNotIn(f.SECRET, data)
                self.assertNotIn("Return JSON with integer amount", data)
                self.assertNotIn("नमस्ते", data)
                self.assertNotIn("Bearer", data)
        return result

    async def test_complete_23_call_resume_functional_pass_economics_stays_blocked(self):
        calls = []
        async def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1", "status": "ready"})
            calls.append(request)
            return mock_response(request)
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            root, config, _, _ = seed(profile)
            self.assertEqual(await self.exercise(profile, root, config, handler), 0)
            checkpoint, state = ci.load(root)
            result = ci.conclusions(checkpoint, state)
            self.assertEqual(result["functional_staging"], "PASSED")
            self.assertEqual(result["economic_accounting"], "UNVERIFIED")
            self.assertEqual(result["economic_calibration"], "BLOCKED_BY_PROVIDER_ACCOUNTING")
            self.assertFalse(result["optimization_enabled"])
            self.assertEqual(result["streaming"], "PASSED")
            self.assertEqual(result["cumulative_attempts"], 78)
            self.assertEqual(len(calls), 23)
            self.assertEqual(calls[0].content, calls[1].content)
            self.assertEqual([str(r.url) for r in calls[:2]], [s.PROVIDER_ENDPOINT, s.GATEWAY_ENDPOINT])
            self.assertTrue(all(r.extensions["timeout"]["read"] == 90 for r in calls[:2]))
            self.assertTrue(all(r.extensions["timeout"]["read"] == 30 for r in calls[2:]))
            self.assertTrue(all("authorization" not in r.headers for r in calls))
            self.assertTrue(all(r["reasoning_tokens"] == 0 for r in state["observations"]))
            self.assertEqual(len(state["observations"][0]["outbound_request_body_sha256"]), 64)
            self.assertEqual(state["observations"][0]["outbound_request_body_sha256"], state["observations"][1]["outbound_request_body_sha256"])
            metrics = ci.read_json(profile / "run/metrics.json")
            self.assertEqual(metrics["input_tokens_avoided"], 0)
            self.assertEqual(metrics["gate"], "NOT_PASSED")
            self.assertIn("FUNCTIONAL STAGING: PASSED", (profile / "STAGING_REPORT_RC1.md").read_text())

    async def test_direct_timeout_stops_before_siriusx_and_never_retries(self):
        calls = []
        async def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            calls.append(1)
            raise httpx.ReadTimeout(f.SECRET)
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            root, config, _, _ = seed(profile)
            self.assertEqual(await self.exercise(profile, root, config, handler), 2)
            checkpoint, state = ci.load(root)
            self.assertEqual(calls, [1])
            self.assertEqual(state["status"], "STOPPED")
            self.assertEqual(ci.conclusions(checkpoint, state)["provider_latency"], "UNRESOLVED")
            self.assertEqual(state["expected_attempts"], 56)
            self.assertEqual(Decimal(state["expected_charged_or_reserved_usd"]), Decimal("0.01788165") + Decimal("0.0033728"))
            with self.assertRaises(s.StagingStop):
                await ci.run(f.KEY, root)
            self.assertEqual(calls, [1])

    async def test_f_proxy_failure_stops_before_checkpoint_continuation(self):
        calls = []
        async def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            calls.append(str(request.url))
            if str(request.url) == s.GATEWAY_ENDPOINT:
                return httpx.Response(504, json={"secret": f.SECRET})
            return mock_response(request)
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            root, config, _, _ = seed(profile)
            self.assertEqual(await self.exercise(profile, root, config, handler), 2)
            _, state = ci.load(root)
            self.assertEqual(calls, [s.PROVIDER_ENDPOINT, s.GATEWAY_ENDPOINT])
            self.assertEqual(state["stop_reason"], "HTTP_ERROR")
            self.assertEqual(state["observations"][-1]["http_status"], 504)
            self.assertEqual(state["observations"][-1]["returned_model_id"], None)

    async def test_wall_deadline_cancels_trickled_bytes_and_closes_response(self):
        stream = Fragments(json.dumps(f.response('{"amount":50}')).encode(), slow=True)
        async def handler(request):
            return httpx.Response(200, stream=stream)
        seen = []
        async def short_deadline(coroutine, seconds):
            seen.append(seconds)
            return await asyncio.wait_for(coroutine, timeout=0.015)
        with TemporaryDirectory() as temporary:
            config = s.load_config()
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with patch.object(ci, "wait_exchange", side_effect=short_deadline):
                    record = await ci.observe(client, config, ledger, ci.step("F", "DIRECT", diagnostic=True),
                                              "00000000-0000-4000-8000-000000000001", f.KEY)
            self.assertEqual(seen, [90])
            self.assertEqual(record.error, "TIMEOUT")
            self.assertTrue(stream.closed)
            self.assertEqual(ledger.attempts, 1)
            self.assertEqual(ledger.charged, Decimal("0.0033728"))

    async def test_body_mutation_cannot_dispatch_or_continue(self):
        calls = []
        async def mutation(request):
            request._content = b'{"secret":"TEST_DATA_MUTATION"}'
        async def handler(request):
            calls.append(1)
            return mock_response(request)
        with TemporaryDirectory() as temporary:
            config = s.load_config()
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler), event_hooks={"request": [mutation]}) as client:
                record = await ci.observe(client, config, ledger, ci.step("F", "DIRECT", diagnostic=True),
                                          "00000000-0000-4000-8000-000000000001", f.KEY)
            self.assertEqual(record.error, "PARITY_FAIL")
            self.assertFalse(record.outbound_bytes_match_synthetic_reference)
            self.assertEqual(calls, [])
            self.assertNotIn("TEST_DATA_MUTATION", json.dumps(ci.metadata(record)))

    async def test_wrong_model_schema_quality_or_invalid_usage_stops(self):
        bad = [f.response('{"amount":500}'), f.response('{"amount":50.0}'), f.response('{"amount":50}') | {"model": f.SECRET},
               f.response('{"amount":50}', counts=f.usage() | {"total_tokens": 1234}),
               f.response('{"amount":50}', counts=f.usage() | {"reasoning_tokens": 500})]
        for data in bad:
            with self.subTest(case="TEST_DATA"), TemporaryDirectory() as temporary:
                config = s.load_config()
                ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=data))) as client:
                    record = await ci.observe(client, config, ledger, ci.step("F", "DIRECT", diagnostic=True),
                                              "00000000-0000-4000-8000-000000000001", f.KEY)
                self.assertNotEqual(record.error, "NONE")
                self.assertNotIn(f.SECRET, json.dumps(ci.metadata(record)))

    def test_checkpoint_tampering_or_uncertain_intent_cannot_replay(self):
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            root, _, checkpoint, state = seed(profile)
            ci.atomic_json(root / "checkpoint.json", checkpoint | {"messages": [{"content": f.SECRET}]})
            with self.assertRaises(s.StagingStop) as caught:
                ci.load(root)
            self.assertNotIn(f.SECRET, str(caught.exception))
            ci.atomic_json(root / "checkpoint.json", checkpoint)
            ci.atomic_json(root / "state.json", state | {"status": "IN_FLIGHT"})
            self.assertEqual(ci.load(root)[1]["status"], "IN_FLIGHT")

    def test_insufficient_count_or_spend_rejects_entire_continuation(self):
        with TemporaryDirectory() as temporary:
            config = s.load_config()
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            ledger.attempts = 55
            self.assertEqual(ci.admission(config, ledger, 23), Decimal("0.0775744"))
            ledger.attempts = 78
            with self.assertRaises(s.StagingStop):
                ci.admission(config, ledger, 23)
            ledger.attempts, ledger.charged = 55, Decimal("0.95")
            with self.assertRaises(s.StagingStop):
                ci.admission(config, ledger, 23)

    async def test_unknown_reasoning_is_not_imputed_zero(self):
        with TemporaryDirectory() as temporary:
            config = s.load_config()
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=f.response('{"amount":50}')))) as client:
                record = await ci.observe(client, config, ledger, ci.step("F", "DIRECT", diagnostic=True),
                                          "00000000-0000-4000-8000-000000000001", f.KEY)
            self.assertIsNone(record.reasoning_tokens)
            self.assertEqual(record.total_tokens, record.prompt_tokens + record.completion_tokens)

    async def test_nullable_stream_tool_fields_preserve_text_and_partial_arguments(self):
        # Optional delta fields may be explicitly null in compatible responses.
        for code in ("A", "E"):
            if code == "A":
                deltas = [{"content": "4", "tool_calls": None}, {"content": None, "tool_calls": None}]
            else:
                deltas = [
                    {"content": None, "tool_calls": [{"index": 0, "function": {"name": "synthetic_lookup", "arguments": None}}]},
                    {"tool_calls": [{"index": 0, "function": {"name": None, "arguments": '{"amount":'}}]},
                    {"tool_calls": [{"index": 0, "function": {"arguments": "50}"}}]},
                    {"tool_calls": [{"index": 0, "function": None}]},
                ]
            events = [{"model": s.MODEL, "choices": [{"delta": d}], "usage": None} for d in deltas]
            events.append({"model": s.MODEL, "choices": [], "usage": f.usage() | {"reasoning_tokens": 0}})
            wire = ("".join("data: " + json.dumps(e) + "\n\n" for e in events) + "data: [DONE]\n\n").encode()
            with self.subTest(code=code), TemporaryDirectory() as temporary:
                config = s.load_config()
                ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, stream=Fragments(wire)))) as client:
                    record = await ci.observe(client, config, ledger, ci.step(code, "DIRECT", True),
                                              "00000000-0000-4000-8000-000000000001", f.KEY)
                self.assertEqual(record.error, "NONE")
                self.assertEqual(record.quality, "PASS")

    async def test_manual_stream_continuation_keeps_failed_evidence_and_never_replays_F(self):
        first_calls, next_calls = [], []
        async def stopped_handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            first_calls.append(json.loads(request.content))
            if json.loads(request.content)["stream"]:
                return httpx.Response(200, stream=Fragments(b"data: INVALID_TEST_DATA\n\n"))
            return mock_response(request)
        async def next_handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            next_calls.append(json.loads(request.content))
            return mock_response(request)
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            root, config, _, _ = seed(profile)
            self.assertEqual(await self.exercise(profile, root, config, stopped_handler), 2)
            original_state = (root / "state.json").read_bytes()
            destination = profile / "run/checkpoint-stream-continuation"
            checkpoint, state = ci.prepare_stream_continuation(root, destination)
            self.assertEqual(state["next_step"], 9)
            self.assertEqual(state["expected_attempts"], 65)
            self.assertEqual(len(checkpoint["plan"]) - state["next_step"], 14)
            self.assertEqual((root / "state.json").read_bytes(), original_state)
            self.assertEqual(await self.exercise(profile, destination, config, next_handler), 0)
            checkpoint, state = ci.load(destination)
            result = ci.conclusions(checkpoint, state)
            self.assertEqual(result["cumulative_attempts"], 79)
            self.assertEqual(result["new_attempts"], 24)  # Includes the failed reserved stream.
            self.assertEqual(result["functional_staging"], "PASSED")
            self.assertEqual(len(next_calls), 14)
            self.assertTrue(all(r["stream"] for r in next_calls))
            self.assertEqual((root / "state.json").read_bytes(), original_state)

    async def test_malformed_nullable_field_types_are_still_rejected(self):
        for delta in ({"content": 4}, {"tool_calls": False}, {"tool_calls": [{"index": 0, "function": "invalid"}]}):
            wire = ("data: " + json.dumps({"model": s.MODEL, "choices": [{"delta": delta}]}) + "\n\n").encode()
            with TemporaryDirectory() as temporary:
                config = s.load_config()
                ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, stream=Fragments(wire)))) as client:
                    record = await ci.observe(client, config, ledger, ci.step("A", "DIRECT", True),
                                              "00000000-0000-4000-8000-000000000001", f.KEY)
                self.assertEqual(record.error, "STREAM_INVALID")

    async def test_permitted_network_path_preserves_blocked_dispatch_and_budget(self):
        async def handler(request):
            if request.method == "GET":
                return httpx.Response(200, json={"version": "0.1.0-rc.1"})
            if json.loads(request.content)["stream"]:
                raise httpx.ConnectError(f.SECRET)
            return mock_response(request)
        with TemporaryDirectory() as temporary:
            profile = Path(temporary)
            source, config, _, _ = seed(profile)
            self.assertEqual(await self.exercise(profile, source, config, handler), 2)
            source_bytes = (source / "state.json").read_bytes()
            ledger_bytes = (profile / "run/spend-ledger.json").read_bytes()
            destination = profile / "run/checkpoint-network-permitted"
            _, state = nr.prepare(source, destination)
            self.assertEqual(state["next_step"], 9)
            self.assertEqual(state["expected_attempts"], 65)
            self.assertEqual((source / "state.json").read_bytes(), source_bytes)
            self.assertEqual((profile / "run/spend-ledger.json").read_bytes(), ledger_bytes)


if __name__ == "__main__":
    unittest.main()
