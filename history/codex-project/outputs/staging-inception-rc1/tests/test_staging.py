"""Offline harness tests. All response bodies and credentials are TEST DATA."""
from dataclasses import replace, asdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import io
import json
import logging
import random
import sys
import unittest
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import staging as s
from corpus import CORPUS, Case

SECRET = "TEST_DATA_गुप्त_秘密_🔐"
KEY = "TEST_DATA_FAKE_KEY_DO_NOT_USE"


def usage(inputs=50, cached=0, completions=1):
    return {"prompt_tokens": inputs, "completion_tokens": completions, "total_tokens": inputs + completions,
            "prompt_tokens_details": {"cached_tokens": cached}}


def response(text="4", *, counts=None, tool_calls=None):
    return {"model": s.MODEL, "choices": [{"message": {"role": "assistant", "content": text,
            "tool_calls": tool_calls or []}}], "usage": counts or usage()}


def receipt(**changes):
    record = s.Receipt("00000000-0000-4000-8000-000000000001", "2026-09-26T10:00:00Z", "A", "SIRIUSX",
        "INCEPTION", s.MODEL, False, "NO_OP", "NO_MEANINGFUL_SAVING", 10, False, 50, 0, 1,
        "0.0000216", "0.00084", "0.0008184", -40, "0", None, None, 100, "PASS", "NONE", "PRESERVED", 200, "NONE")
    return replace(record, **changes)


class FragmentStream(httpx.SyncByteStream):
    def __init__(self, data, size=1, fail=False):
        self.data, self.size, self.fail = data, size, fail
    def __iter__(self):
        for start in range(0, len(self.data), self.size):
            yield self.data[start:start + self.size]
        if self.fail:
            raise httpx.ReadError(SECRET)


def stream_body(text="4", *, include_usage=True, done=True):
    data = "data: " + json.dumps({"model": s.MODEL, "choices": [{"delta": {"content": text}}]}, ensure_ascii=False) + "\r\n\r\n"
    if include_usage:
        data += "data: " + json.dumps({"model": s.MODEL, "choices": [], "usage": usage()}) + "\n\n"
    if done:
        data += "data: [DONE]\n\n"
    return data.encode("utf-8")


class ConfigTests(unittest.TestCase):
    def test_release_integrity(self):
        s.verify_release()
    def test_single_provider_closed_configuration(self):
        config = s.load_config()
        self.assertEqual(config["maximum_requests"], 100)
        self.assertEqual(config["active_strategies"], ["NO_OP"])
        self.assertEqual(config["request_concurrency"], 1)
    def test_invalid_configuration_never_echoes_values(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.json"
            for field, value in (("endpoint", "https://bad.invalid/" + SECRET), ("model", SECRET),
                                 ("maximum_requests", 101), ("maximum_requests", True),
                                 ("active_strategies", ["SEMANTIC_COMPRESSION"]),
                                 ("input_cost_per_million_usd", "NaN"), ("extra", {"authorization": SECRET})):
                with self.subTest(field=field):
                    config = s.load_config()
                    config[field] = value
                    path.write_text(json.dumps(config))
                    with self.assertRaises(s.StagingStop) as caught:
                        s.load_config(path)
                    self.assertNotIn(SECRET, str(caught.exception))
    def test_corpus_payloads_are_independent_and_within_cap(self):
        config = s.load_config()
        for case in CORPUS:
            payload = case.payload(s.MODEL)
            self.assertLessEqual(len(json.dumps(payload, ensure_ascii=False).encode()) + 4096, config["maximum_context_tokens"])
            self.assertNotIn("store", payload)
            self.assertIs(payload["diffusing"], False)
            self.assertEqual(payload["reasoning_effort"], "instant")
            self.assertEqual(payload["temperature"], 0.5)
            payload["messages"].clear()
            self.assertTrue(case.payload(s.MODEL)["messages"])


class EconomicsTests(unittest.TestCase):
    def test_cache_discount_is_applied_once(self):
        config = s.load_config()
        self.assertEqual(s.provider_cost(config, 50000, 40000, 100), Decimal("0.002875"))
        self.assertEqual(s.provider_cost(config, 20000, 0, 100), Decimal("0.004075"))
    def test_bad_usage_is_rejected(self):
        for count in (usage(-1), usage(cached=100), usage(completions=True),
                      {"prompt_tokens": 50}, usage() | {"total_tokens": 500},
                      usage() | {"prompt_tokens_details": {}}, usage() | {"prompt_tokens": SECRET}):
            with self.subTest(count=None):
                with self.assertRaises(s.StagingStop) as caught:
                    s.checked_usage({"usage": count})
                self.assertEqual(str(caught.exception), "USAGE_INVALID")
    def test_cost_rejects_infinite_negative_and_bool(self):
        for count in (True, -1, float("inf"), 10_000_001, SECRET):
            with self.assertRaises(s.StagingStop):
                s.provider_cost(s.load_config(), count, 0, 1)
    def test_cap_reservation_survives_restart(self):
        with TemporaryDirectory() as temporary:
            config = s.load_config() | {"maximum_requests": 2}
            path = Path(temporary) / "ledger.json"
            ledger = s.SpendLedger(config, path)
            reserve = ledger.reserve(CORPUS[0].payload(s.MODEL))
            restarted = s.SpendLedger(config, path)
            self.assertEqual(restarted.attempts, 1)
            self.assertEqual(restarted.charged, reserve)
            restarted.reserve(CORPUS[0].payload(s.MODEL))
            with self.assertRaises(s.StagingStop):
                restarted.reserve(CORPUS[0].payload(s.MODEL))
            self.assertEqual(s.SpendLedger(config, path).attempts, 2)
    def test_total_cap_prevents_network_admission(self):
        with TemporaryDirectory() as temporary:
            config = s.load_config() | {"total_spend_ceiling_usd": "0.000001"}
            ledger = s.SpendLedger(config, Path(temporary) / "ledger.json")
            with self.assertRaises(s.StagingStop):
                ledger.reserve(CORPUS[0].payload(s.MODEL))
            self.assertEqual(ledger.attempts, 0)
    def test_per_request_and_context_caps(self):
        with TemporaryDirectory() as temporary:
            config = s.load_config()
            for changed in (config | {"per_request_spend_ceiling_usd": "0.000001"},
                            config | {"maximum_context_tokens": 10}):
                ledger = s.SpendLedger(changed, Path(temporary) / "ledger.json")
                with self.assertRaises(s.StagingStop):
                    ledger.reserve(CORPUS[0].payload(s.MODEL))
                self.assertEqual(ledger.attempts, 0)
    def test_settlement_keeps_actual_cost_and_blocks_overrun(self):
        with TemporaryDirectory() as temporary:
            ledger = s.SpendLedger(s.load_config(), Path(temporary) / "ledger.json")
            reserve = ledger.reserve(CORPUS[0].payload(s.MODEL))
            with self.assertRaises(s.StagingStop):
                ledger.settle(reserve, reserve + Decimal("0.0001"))
            self.assertGreater(s.SpendLedger(s.load_config(), ledger.path).charged, reserve)
    def test_tampered_ledger_blocks_and_does_not_reset(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.json"
            path.write_text(json.dumps({"attempts": 0, "charged_or_reserved_usd": "NaN", "model": s.MODEL}))
            with self.assertRaises(s.StagingStop):
                s.SpendLedger(s.load_config(), path)


class SSETests(unittest.TestCase):
    def test_every_split_of_unicode_sse(self):
        raw = stream_body("नमस्ते 🌍")
        expected = [json.dumps({"model": s.MODEL, "choices": [{"delta": {"content": "नमस्ते 🌍"}}]}, ensure_ascii=False),
                    json.dumps({"model": s.MODEL, "choices": [], "usage": usage()}), "[DONE]"]
        for split in range(len(raw) + 1):
            buffer = s.SSEBuffer()
            self.assertEqual(buffer.feed(raw[:split]) + buffer.feed(raw[split:]), expected)
            buffer.finish()
    def test_seeded_random_fragmentation_and_comments(self):
        raw = b": keepalive\n\n" + stream_body("秘密 🌍 गुप्त")
        generator = random.Random(42)
        for _ in range(200):
            buffer, events, start = s.SSEBuffer(), [], 0
            while start < len(raw):
                size = generator.randint(1, 27)
                events.extend(buffer.feed(raw[start:start + size]))
                start += size
            buffer.finish()
            self.assertEqual(events[-1], "[DONE]")
            self.assertEqual(json.loads(events[0])["choices"][0]["delta"]["content"], "秘密 🌍 गुप्त")
    def test_partial_event_cannot_be_discarded(self):
        for data in (b"data: {", b"data: {}\n", b"data: \xff\n\n", b"junk\n\n"):
            with self.assertRaises((s.StagingStop, UnicodeDecodeError)):
                buffer = s.SSEBuffer()
                buffer.feed(data)
                buffer.finish()
    def test_multiline_event_and_multiple_events(self):
        buffer = s.SSEBuffer()
        self.assertEqual(buffer.feed(b'data: {\ndata: "x":1}\n\ndata: [DONE]\n\n'), ['{\n"x":1}', '[DONE]'])
        buffer.finish()
    def test_bounded_stream(self):
        with self.assertRaises(s.StagingStop):
            s.SSEBuffer().feed(b"a" * 1_048_577)


class PrivacyTests(unittest.TestCase):
    def test_metadata_rejects_nested_dictionary_and_secret_labels(self):
        for field, value in (("error", SECRET), ("model", SECRET), ("case", SECRET),
                             ("reason_code", {"messages": [{"content": SECRET}]}), ("request_id", SECRET),
                             ("provider_cost_usd", "NaN"), ("input_tokens", SECRET),
                             ("evaluator_result", SECRET), ("total_latency_ms", float("nan"))):
            with self.assertRaises(s.StagingStop) as caught:
                s.metadata(replace(receipt(), **{field: value}))
            self.assertNotIn(SECRET, str(caught.exception))
    def test_dictionary_cannot_be_written_as_receipt(self):
        with self.assertRaises(s.StagingStop):
            s.metadata(asdict(receipt()) | {"content": SECRET})
    def test_thousands_of_metadata_serializations(self):
        for i in range(3000):
            data = json.dumps(s.metadata(replace(receipt(), input_tokens=i)))
            self.assertNotIn(SECRET, data)
            self.assertNotIn("authorization", data)
    def test_auth_and_body_do_not_enter_metadata_logs_or_errors(self):
        with TemporaryDirectory() as temporary:
            log = io.StringIO()
            handler = logging.StreamHandler(log)
            logging.getLogger().addHandler(handler)
            captured = []
            def handler_http(req):
                captured.append(req)
                self.assertEqual(req.headers["authorization"], "Bearer " + KEY)
                return httpx.Response(401, json={"error": SECRET}, headers={"set-cookie": "synthetic=" + KEY})
            try:
                with httpx.Client(transport=httpx.MockTransport(handler_http)) as client:
                    output = Path(temporary)
                    ledger = s.SpendLedger(s.load_config(), output / "ledger.json")
                    with self.assertRaises(s.StagingStop) as caught:
                        case = Case("A", ({"role": "user", "content": SECRET},), "4")
                        s.request(client, s.load_config(), ledger, case, KEY, "DIRECT", output=output)
                    self.assertEqual(str(caught.exception), "HTTP_ERROR")
                    self.assertNotIn("authorization", captured[0].headers)
                    self.assertEqual(len(client.cookies), 0)
                for file in output.iterdir():
                    self.assertNotIn(SECRET, file.read_text())
                    self.assertNotIn(KEY, file.read_text())
                self.assertNotIn(SECRET, log.getvalue())
                self.assertNotIn(KEY, log.getvalue())
                self.assertGreater(ledger.charged, 0)
            finally:
                logging.getLogger().removeHandler(handler)


class RequestTests(unittest.TestCase):
    def invoke(self, reply, *, case=None, stream=False):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            ledger = s.SpendLedger(s.load_config(), output / "ledger.json")
            with httpx.Client(transport=httpx.MockTransport(reply)) as client:
                return s.request(client, s.load_config(), ledger, case or CORPUS[0], KEY,
                                 "DIRECT", stream=stream, output=output)
    def test_nonstream_usage_and_quality(self):
        record = self.invoke(lambda req: httpx.Response(200, json=response()))
        self.assertEqual(record.input_tokens, 50)
        self.assertEqual(record.evaluator_result, "PASS")
        self.assertIsNone(record.time_to_first_token_ms)
    def test_stream_one_byte_fragments_and_usage(self):
        record = self.invoke(lambda req: httpx.Response(200, stream=FragmentStream(stream_body("नमस्ते 🌍"))),
                             case=CORPUS[7], stream=True)
        self.assertEqual(record.evaluator_result, "PASS")
        self.assertIsNotNone(record.time_to_first_token_ms)
    def test_stream_multiple_events_in_one_chunk(self):
        record = self.invoke(lambda req: httpx.Response(200, content=stream_body()), stream=True)
        self.assertEqual(record.completion_tokens, 1)
    def test_stream_must_include_usage_and_done(self):
        for body in (stream_body(include_usage=False), stream_body(done=False), stream_body() + b"data: {}\n\n"):
            with self.assertRaises(s.StagingStop):
                self.invoke(lambda req: httpx.Response(200, content=body), stream=True)
    def test_timeout_disconnect_and_http_errors_are_fixed(self):
        for value in (httpx.ReadTimeout(SECRET), httpx.ReadError(SECRET), 429, 500):
            def handler(req):
                if isinstance(value, Exception):
                    raise value
                return httpx.Response(value, text=SECRET)
            with self.assertRaises(s.StagingStop) as caught:
                self.invoke(handler)
            self.assertNotIn(SECRET, str(caught.exception))
    def test_broken_stream_raises_without_retry(self):
        calls = []
        def handler(req):
            calls.append(1)
            return httpx.Response(200, stream=FragmentStream(stream_body(done=False), fail=True))
        with self.assertRaises(s.StagingStop):
            self.invoke(handler, stream=True)
        self.assertEqual(calls, [1])
    def test_tool_arguments_and_structured_response(self):
        calls = [{"function": {"name": "synthetic_lookup", "arguments": '{"amount":50}'}}]
        self.assertEqual(self.invoke(lambda req: httpx.Response(200, json=response(None, tool_calls=calls)),
                                    case=CORPUS[4]).evaluator_result, "PASS")
        self.assertEqual(self.invoke(lambda req: httpx.Response(200, json=response('{"amount":50}')),
                                    case=CORPUS[6]).evaluator_result, "PASS")
    def test_tool_stream_argument_fragments(self):
        parts = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "synthetic_lookup", "arguments": '{"amount":'}}]}}]},
                 {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '50}'}}]}}]},
                 {"choices": [], "usage": usage()}]
        raw = ("".join("data: " + json.dumps(part | {"model": s.MODEL}) + "\n\n" for part in parts) + "data: [DONE]\n\n").encode()
        record = self.invoke(lambda req: httpx.Response(200, stream=FragmentStream(raw)), case=CORPUS[4], stream=True)
        self.assertEqual(record.evaluator_result, "PASS")
    def test_numbers_negations_and_code_quality_failures(self):
        for code, value in (("I", "500"), ("J", "red"), ("H", "50"), ("F", '{"amount":500}'), ("G", "wrong")):
            with self.assertRaises(s.StagingStop) as caught:
                self.invoke(lambda req: httpx.Response(200, json=response(value)), case=next(c for c in CORPUS if c.code == code))
            self.assertEqual(str(caught.exception), "QUALITY_FAIL")
    def test_malformed_json_fuzz_is_sanitized(self):
        randomizer = random.Random(5)
        for _ in range(100):
            raw = randomizer.randbytes(randomizer.randint(1, 100))
            with self.assertRaises(s.StagingStop) as caught:
                self.invoke(lambda req: httpx.Response(200, content=raw))
            self.assertEqual(str(caught.exception), "USAGE_INVALID")
    def test_wrong_observed_model_cannot_use_configured_pricing(self):
        with self.assertRaises(s.StagingStop) as caught:
            self.invoke(lambda req: httpx.Response(200, json=response() | {"model": "OTHER_MODEL"}))
        self.assertEqual(str(caught.exception), "USAGE_INVALID")
    def test_noop_reports_no_attributable_optimization_saving(self):
        direct = receipt(route="DIRECT", strategy="DIRECT", reason_code="DIRECT_BASELINE", provider_cost_usd="0.001", input_tokens=50)
        proxy = receipt(provider_cost_usd="0.0005", cached_tokens=40, input_tokens=50, total_latency_ms=110)
        report = s.summary([direct, proxy], "CACHE_MEASUREMENT", "NONE")
        self.assertEqual(report["attributable_optimizer_net_saving_usd"], "0")
        self.assertEqual(report["input_tokens_avoided"], 0)
        self.assertEqual(report["paired_observed_cost_difference_usd"], "0.0005")
        self.assertEqual(report["gate"], "NOT_PASSED")

    def test_whole_run_order_caps_and_final_request_gate(self, *, collect_calibration=False, usage_variation=False):
        calls = []
        def handler(req):
            if req.method == "GET":
                return httpx.Response(200, json={"status": "ready"} if req.url.path.endswith("ready") else {"version": "0.1.0-rc.1"})
            data = json.loads(req.content)
            calls.append((str(req.url), data))
            counts = usage(inputs=51 if usage_variation and str(req.url) == s.GATEWAY_ENDPOINT else 50)
            matched = next((case for case in CORPUS if case.payload(s.MODEL, stream=data["stream"]) == data), None)
            expected = matched.expected if matched else "READY"
            if matched and matched.structured:
                expected = '{"amount":50}'
            tool_calls = [{"function": {"name": "synthetic_lookup", "arguments": '{"amount":50}'}}] if matched and matched.force_tool else []
            if data["stream"]:
                parts = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "function": tool_calls[0]["function"]}]} if tool_calls else {"content": expected}}]},
                         {"choices": [], "usage": counts}]
                body = ("".join("data: " + json.dumps(part | {"model": s.MODEL}, ensure_ascii=False) + "\n\n" for part in parts) + "data: [DONE]\n\n").encode()
                return httpx.Response(200, stream=FragmentStream(body))
            return httpx.Response(200, json=response(expected, tool_calls=tool_calls, counts=counts))
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            client = httpx.Client(transport=httpx.MockTransport(handler))
            capture = io.StringIO()
            with patch.object(s.httpx, "Client", return_value=client), patch.object(s, "write_report") as report, patch.object(s, "sleep") as pacing, patch("sys.stdout", capture):
                code = s.run(KEY, output=output, collect_calibration=collect_calibration)
            self.assertEqual(code, 2)
            self.assertEqual(len(calls), 36)
            self.assertEqual(pacing.call_count, 35)
            self.assertTrue(all(0 <= call.args[0] <= 10 for call in pacing.call_args_list))
            self.assertTrue(all(url == s.PROVIDER_ENDPOINT for url, _ in calls[:11]))
            self.assertTrue(all(url == s.GATEWAY_ENDPOINT for url, _ in calls[11:22]))
            self.assertEqual([data for _, data in calls[:11]], [data for _, data in calls[11:22]])
            self.assertEqual(report.call_args.args[0]["stop_reason"], "RC1_DEDUPE_ADAPTER_NOT_CONFIGURED")
            self.assertEqual(report.call_args.args[0]["gate"], "NOT_PASSED")
            self.assertEqual(report.call_args.args[0]["input_tokens_avoided"], 0)
            status = json.loads((output / "calibration-status.json").read_text())
            self.assertEqual(status["economic_calibration"], "UNVERIFIED")
            self.assertEqual(status["outgoing_body_checks"], 36)
            self.assertEqual(status["outgoing_body_checks_passed"], 36)
            self.assertEqual(status["collection_only"], collect_calibration)
            self.assertNotIn(KEY, capture.getvalue())
            for file in output.iterdir():
                self.assertNotIn(KEY, file.read_text())
                self.assertNotIn("What is 2 plus 2", file.read_text())


if __name__ == "__main__":
    unittest.main()
