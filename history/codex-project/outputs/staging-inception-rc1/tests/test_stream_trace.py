"""Offline probes: fragmented synthetic UTF-8, closed metadata, no paid calls."""
import asyncio
import contextlib
import copy
import io
import json
import random
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checkpoint_investigation as ci
import g_stream_investigation as gi
import g_stream_partner as gp
import observer_gateway as og
import staging as s
import stream_trace as t
import test_staging as f

TRIAL = "00000000-0000-4000-8000-000000000001"


class Segments(httpx.AsyncByteStream):
    def __init__(self, chunks, failure=None):
        self.chunks, self.failure, self.closed = chunks, failure, False
    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.failure:
            raise self.failure(f.SECRET)
    async def aclose(self):
        self.closed = True


def wire(text=None):
    return f.stream_body(text if text is not None else t.G.expected)


class TraceTests(unittest.IsolatedAsyncioTestCase):
    def test_upstream_reply_check_retains_metadata_and_discards_text(self):
        for reply in (t.G.expected, '"' + t.G.expected + '"', f.SECRET):
            p = t.Probe("SIRIUSX_SERVER")
            p.outbound = t.outbound_metadata(httpx.Request("POST", s.PROVIDER_ENDPOINT,
                json=t.G.payload(s.MODEL, stream=True), headers={"accept": "text/event-stream", "accept-encoding": "identity"}))
            p.frame.feed(wire(reply))
            p.frame.finish()
            p.frame.finish()
            data = p.metadata()
            self.assertEqual(data["framing"]["synthetic_output_check"], "PASS" if reply == t.G.expected else "FAIL")
            self.assertEqual(data["framing"]["expected_text_present"], t.G.expected in reply)
            self.assertEqual(p.frame._reply, "")
            self.assertNotIn(reply, json.dumps(data, ensure_ascii=False))

    def test_original_saved_trace_schema_is_still_valid(self):
        data = t.Probe("DIRECT_CLIENT").metadata()
        del data["framing"]["synthetic_output_check"]
        del data["framing"]["expected_text_present"]
        t.validate_probe(data)

    def test_g_request_allowlist_and_headers(self):
        request = httpx.Request("POST", s.PROVIDER_ENDPOINT, json=t.G.payload(s.MODEL, stream=True), headers={
            "authorization": f.KEY, "accept": "text/event-stream", "accept-encoding": "identity"})
        data = t.outbound_metadata(request)
        self.assertNotIn(f.KEY, json.dumps(data))
        self.assertTrue(data["semantic_payload_matches"])
        for change in (t.G.payload(s.MODEL, stream=True) | {"temperature": 1}, {"messages": f.SECRET}):
            with self.assertRaises(s.StagingStop) as caught:
                t.outbound_metadata(httpx.Request("POST", s.PROVIDER_ENDPOINT, json=change))
            self.assertNotIn(f.SECRET, str(caught.exception))

    def test_only_exact_public_cache_template_allowed(self):
        for item in gi.PLAN[4:]:
            self.assertTrue(t.known_payload(ci.case_for(item, TRIAL).payload(s.MODEL, stream=True)))
        bad = ci.case_for(gi.PLAN[4], TRIAL).payload(s.MODEL, stream=True)
        bad["messages"][0]["content"] += f.SECRET
        self.assertFalse(t.known_payload(bad))

    def test_all_byte_boundaries_and_random_splits(self):
        data = wire()
        partitions = [[data], [data[n:n+1] for n in range(len(data))]]
        partitions += [[data[:n], data[n:]] for n in range(1, len(data))]
        for seed in range(20):
            rng, chunks, n = random.Random(seed), [], 0
            while n < len(data):
                size = rng.randint(1, 50)
                chunks.append(data[n:n+size])
                n += size
            partitions.append(chunks)
        for chunks in partitions:
            p, pieces = t.Probe("DIRECT_CLIENT"), []
            for chunk in chunks:
                p.frame.feed(chunk, lambda e, pieces=pieces: pieces.extend(c["delta"].get("content", "") for c in e["choices"]))
            p.frame.finish()
            self.assertEqual(p.frame.parser_status, "NONE")
            self.assertEqual("".join(pieces), t.G.expected)
            self.assertEqual(p.frame.total_bytes, len(data))
            self.assertTrue(p.frame.done)
            self.assertEqual(p.frame.usage, (50, 0, 1))
            t.validate_probe(p.metadata())

    def test_utf8_and_sse_splits_recorded_without_content(self):
        p = t.Probe("DIRECT_CLIENT")
        for n in wire():
            p.frame.feed(bytes([n]))
        p.frame.finish()
        data = p.metadata()
        self.assertTrue(data["framing"]["event_boundaries_span_chunks"])
        self.assertTrue(data["framing"]["UTF8_codepoints_span_chunks"])
        self.assertNotIn(t.G.expected, json.dumps(data, ensure_ascii=False))
        self.assertEqual(data["framing"]["network_chunk_count"], len(wire()))

    def test_malformed_partial_and_post_terminator_rejected(self):
        for raw in (b"data: {\n\n", b"data: ", b"bad\n\n", wire() + b"data: {}\n\n", b"data: \xff\n\n"):
            p = t.Probe("DIRECT_CLIENT")
            p.frame.feed(raw)
            p.frame.finish()
            self.assertNotEqual(p.frame.parser_status, "NONE")

    def test_nested_sensitive_fields_and_nonfinite_metadata_rejected(self):
        baseline = t.Probe("DIRECT_CLIENT").metadata()
        for target in ("durations_ms", "framing", "timestamps_monotonic_seconds", "stage_offsets_ms"):
            data = copy.deepcopy(baseline)
            data[target]["authorization"] = f.SECRET
            with self.assertRaises(s.StagingStop) as caught:
                t.validate_probe(data)
            self.assertNotIn(f.SECRET, str(caught.exception))
        data = copy.deepcopy(baseline)
        data["stage_offsets_ms"]["request_start"] = float("nan")
        with self.assertRaises(s.StagingStop):
            t.validate_probe(data)

    async def test_transport_trace_ignores_sensitive_info(self):
        p = t.Probe("DIRECT_CLIENT")
        await p.transport_trace("http11.send_request_body.complete", {"authorization": f.SECRET})
        await p.transport_trace("http11.receive_response_headers.complete", {"output": f.SECRET})
        self.assertIsNotNone(p.timestamps["request_body_sent"])
        self.assertNotIn(f.SECRET, json.dumps(p.metadata()))

    async def test_observer_preserves_every_segment_and_closes(self):
        chunks = [wire()[n:n+1] for n in range(len(wire()))]
        upstream, p = Segments(chunks), t.Probe("SIRIUSX_SERVER")
        wrapped = og.ObservedStream(upstream, p)
        seen = [chunk async for chunk in wrapped]
        await wrapped.aclose()
        self.assertEqual(seen, chunks)
        self.assertTrue(upstream.closed)
        self.assertEqual(p.frame.parser_status, "NONE")

    async def test_observer_timeout_propagates_no_retry_no_sensitive_metadata(self):
        p = t.Probe("SIRIUSX_SERVER")
        upstream = Segments([b"data: "], httpx.ReadTimeout)
        wrapper = og.ObservedStream(upstream, p)
        with self.assertRaises(httpx.ReadTimeout):
            async for _ in wrapper:
                pass
        await wrapper.aclose()
        self.assertEqual(p.error, "TIMEOUT")
        self.assertNotIn(f.SECRET, json.dumps(p.metadata()))

    def test_observed_client_preserves_timeout_and_transport_parameters(self):
        client = og.observed_client(timeout=30, trust_env=False, follow_redirects=False)
        self.assertEqual(client.timeout.read, 30)
        self.assertFalse(client.trust_env)
        self.assertFalse(client.follow_redirects)
        asyncio.run(client.aclose())

    def test_only_two_G_pairs_then_six_cache_calls(self):
        self.assertEqual(len(gi.PLAN), 10)
        self.assertEqual([i["case"] for i in gi.PLAN], ["G"] * 4 + ["K"] * 3 + ["L"] * 3)
        self.assertEqual([i["route"] for i in gi.PLAN[:4]], ["DIRECT", "SIRIUSX"] * 2)

    async def test_direct_observation_quality_usage_and_no_secrets(self):
        with TemporaryDirectory() as tmp:
            ledger = s.SpendLedger(s.load_config(), Path(tmp) / "ledger.json")
            async def handler(request):
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Segments([wire()]))
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                result = await gi.observe(client, s.load_config(), ledger, gi.PLAN[0], TRIAL, f.KEY, 1)
            self.assertEqual(result["error"], "NONE")
            self.assertEqual(result["quality"], "PASS")
            self.assertEqual(result["observation_timeout_seconds"], 90)
            self.assertEqual(ledger.attempts, 1)
            self.assertNotIn(f.KEY, json.dumps(result))
            self.assertNotIn(t.G.expected, json.dumps(result, ensure_ascii=False))

    async def test_timeout_reservation_retained_and_single_dispatch(self):
        with TemporaryDirectory() as tmp:
            config = s.load_config()
            ledger, calls = s.SpendLedger(config, Path(tmp) / "ledger.json"), []
            async def handler(request):
                calls.append(1)
                raise httpx.ReadTimeout(f.SECRET)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                result = await gi.observe(client, config, ledger, gi.PLAN[0], TRIAL, f.KEY, 1)
            self.assertEqual(result["error"], "TIMEOUT")
            self.assertEqual(len(calls), 1)
            self.assertEqual(ledger.charged, Decimal("0.0033728"))
            self.assertNotIn(f.SECRET, json.dumps(result))

    async def test_gateway_record_includes_validated_actual_outbound_probe(self):
        with TemporaryDirectory() as tmp:
            ledger = s.SpendLedger(s.load_config(), Path(tmp) / "ledger.json")
            async def handler(request):
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Segments([wire()]))
            p = t.Probe("SIRIUSX_SERVER")
            p.outbound = t.outbound_metadata(httpx.Request("POST", s.PROVIDER_ENDPOINT, json=t.G.payload(s.MODEL, stream=True),
                headers={"accept": "text/event-stream", "accept-encoding": "identity"}))
            p.frame.feed(wire())
            p.frame.finish()
            async def fetch(client):
                return p.metadata()
            with patch.object(gi, "fetch_server_probe", fetch):
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    result = await gi.observe(client, s.load_config(), ledger, gi.PLAN[1], TRIAL, f.KEY, 2)
            self.assertEqual(result["error"], "NONE")
            self.assertIsNotNone(result["server_probe"])
            self.assertEqual(gi.classify([result]), "UNKNOWN")

    def test_unknown_historical_cause_is_not_invented(self):
        self.assertEqual(gi.classify([]), "UNKNOWN")
        self.assertEqual(gi.classify([{"case": "G", "route": "DIRECT", "ttft_ms": 31000, "error": "NONE"}]), "PROVIDER_FIRST_BYTE_DELAY")

    async def test_stopped_or_uncertain_journal_never_replays(self):
        for status in ("STOPPED", "IN_FLIGHT", "COMPLETE"):
            with patch.object(gi, "load", return_value=({}, {"status": status})), self.assertRaises(s.StagingStop):
                await gi.run(f.KEY)

    async def test_run_error_stops_before_proxy_repeat_or_cache_and_publishes(self):
        with TemporaryDirectory() as tmp:
            profile, root = Path(tmp), Path(tmp) / "run/g-stream-investigation"
            root.mkdir(parents=True)
            config = s.load_config() | {"minimum_request_interval_seconds": 0}
            checkpoint = {"kind": "EXPLICIT_G_STREAM_PATH_INVESTIGATION", "plan": gi.PLAN, "trial": TRIAL,
                "initial_attempts": 0, "initial_charged_or_reserved_usd": "0", "maximum_new_reserved_usd": "0.0337280"}
            state = {"status": "READY", "next_step": 0, "stop_reason": "NONE", "observations": [],
                "expected_attempts": 0, "expected_charged_or_reserved_usd": "0"}
            ci.atomic_json(root / "checkpoint.json", checkpoint)
            ci.atomic_json(root / "state.json", state)
            ci.atomic_json(root / "previous-metrics.json", s.summary([], "NO_OP_PARITY", "NONE"))
            ledger = s.SpendLedger(config, profile / "run/spend-ledger.json")
            ledger._save()
            calls = []
            async def handler(request):
                if request.method == "GET":
                    return httpx.Response(200, json={"active": False, "probe": None})
                calls.append(1)
                raise httpx.ReadTimeout(f.SECRET)
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            output = io.StringIO()
            with patch.object(s, "ROOT", profile), patch.object(s, "verify_release"), \
                 patch.object(s, "load_config", return_value=config), patch.object(s, "inherited_budget", return_value=(0, Decimal(0))), \
                 patch.object(gi.httpx, "AsyncClient", return_value=client), contextlib.redirect_stdout(output):
                code = await gi.run(f.KEY, root)
            self.assertEqual(code, 2)
            self.assertEqual(calls, [1])
            self.assertEqual(gi.load(root)[1]["status"], "STOPPED")
            self.assertNotIn(f.SECRET, output.getvalue())
            self.assertNotIn(f.KEY, output.getvalue())
            for path in profile.rglob("*"):
                if path.is_file():
                    self.assertNotIn(f.KEY, path.read_text(encoding="utf-8"))
                    self.assertNotIn(f.SECRET, path.read_text(encoding="utf-8"))

    async def test_full_success_only_runs_ten_calls_and_keeps_economic_gate_blocked(self):
        with TemporaryDirectory() as tmp:
            profile, root = Path(tmp), Path(tmp) / "run/g-stream-investigation"
            root.mkdir(parents=True)
            config = s.load_config() | {"minimum_request_interval_seconds": 0}
            checkpoint = {"kind": "EXPLICIT_G_STREAM_PATH_INVESTIGATION", "plan": gi.PLAN, "trial": TRIAL,
                "initial_attempts": 0, "initial_charged_or_reserved_usd": "0", "maximum_new_reserved_usd": "0.0337280"}
            state = {"status": "READY", "next_step": 0, "stop_reason": "NONE", "observations": [],
                "expected_attempts": 0, "expected_charged_or_reserved_usd": "0"}
            ci.atomic_json(root / "checkpoint.json", checkpoint)
            ci.atomic_json(root / "state.json", state)
            ci.atomic_json(root / "previous-metrics.json", s.summary([], "NO_OP_PARITY", "NONE"))
            ledger = s.SpendLedger(config, profile / "run/spend-ledger.json")
            ledger._save()
            calls, latest = [], None
            async def handler(request):
                nonlocal latest
                if request.method == "GET":
                    return httpx.Response(200, json={"active": False, "probe": latest})
                calls.append(str(request.url))
                payload = json.loads(request.content)
                data = wire(t.G.expected if payload == t.G.payload(s.MODEL, stream=True) else "READY")
                if str(request.url) == s.GATEWAY_ENDPOINT:
                    p = t.Probe("SIRIUSX_SERVER")
                    p.outbound = t.outbound_metadata(request)
                    p.frame.feed(data)
                    p.frame.finish()
                    p.mark("stream_completed")
                    latest = p.metadata()
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Segments([data]))
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            output = io.StringIO()
            with patch.object(s, "ROOT", profile), patch.object(s, "verify_release"), \
                 patch.object(s, "load_config", return_value=config), patch.object(s, "inherited_budget", return_value=(0, Decimal(0))), \
                 patch.object(gi.httpx, "AsyncClient", return_value=client), contextlib.redirect_stdout(output):
                code = await gi.run(f.KEY, root)
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 10)
            self.assertEqual(gi.load(root)[1]["status"], "COMPLETE")
            result = ci.read_json(root / "conclusions.json")
            self.assertEqual(result["functional_staging_gate"], "PASSED")
            self.assertEqual(result["economic_accounting"], "UNVERIFIED")
            self.assertEqual(result["streaming_G_classification"], "UNKNOWN")
            self.assertEqual(result["automatic_retries"], 0)
            self.assertNotIn(f.KEY, output.getvalue())
            metrics = ci.read_json(profile / "run/metrics.json")
            self.assertEqual(metrics["input_tokens_avoided"], 0)
            self.assertEqual(metrics["gate"], "NOT_PASSED")

    async def test_unsent_partner_one_call_never_resets_or_retries_failed_direct(self):
        config = s.load_config()
        for failure in (False, True):
            with TemporaryDirectory() as tmp:
                profile, path = Path(tmp), Path(tmp) / "run/partner-state.json"
                path.parent.mkdir()
                direct = t.Probe("DIRECT_CLIENT")
                direct.outbound = t.outbound_metadata(httpx.Request("POST", s.PROVIDER_ENDPOINT,
                    json=t.G.payload(s.MODEL, stream=True), headers={"accept": "text/event-stream", "accept-encoding": "identity"}))
                original = {"status": "STOPPED", "next_step": 1, "observations": [{"route": "DIRECT", "client_probe": direct.metadata()}],
                    "expected_attempts": 0, "expected_charged_or_reserved_usd": "0"}
                server = t.Probe("SIRIUSX_SERVER")
                server.outbound = direct.outbound
                server.frame.feed(wire())
                server.frame.finish()
                calls = []
                async def handler(request, failure=failure, calls=calls):
                    if request.method == "GET":
                        return httpx.Response(200, json={"active": False, "probe": None})
                    calls.append(str(request.url))
                    if failure:
                        raise httpx.ReadTimeout(f.SECRET)
                    return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Segments([wire()]))
                async def fetch(client, server=server):
                    return server.metadata()
                client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                output = io.StringIO()
                with patch.object(gp, "PATH", path), patch.object(gi, "load", return_value=({"trial": TRIAL}, original)), \
                     patch.object(s, "ROOT", profile), patch.object(s, "verify_release"), patch.object(s, "load_config", return_value=config), \
                     patch.object(s, "inherited_budget", return_value=(0, Decimal(0))), \
                     patch.object(gp.httpx, "AsyncClient", return_value=client), patch.object(gi, "fetch_server_probe", fetch), \
                     contextlib.redirect_stdout(output):
                    code = await gp.partner(f.KEY)
                    with self.assertRaises(s.StagingStop):
                        await gp.partner(f.KEY)
                self.assertEqual(code, 2 if failure else 0)
                self.assertEqual(calls, [s.GATEWAY_ENDPOINT])
                self.assertEqual(original["status"], "STOPPED")
                self.assertEqual(original["next_step"], 1)
                self.assertNotIn(f.SECRET, output.getvalue())
                self.assertNotIn(f.KEY, output.getvalue())
                saved = ci.read_json(path)
                self.assertEqual(saved["expected_attempts"], 1)
                self.assertEqual(saved["status"], "STOPPED" if failure else "COMPLETE")
