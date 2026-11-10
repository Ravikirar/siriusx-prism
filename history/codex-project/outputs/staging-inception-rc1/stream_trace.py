# ruff: noqa: BLE001 -- Fixed metadata only; never log payload exceptions.
"""Bounded metadata-only stream probes for the public synthetic G/cache corpus.

HTTPX read segments are called chunks; these are not packet captures. Monotonic
clocks from different processes/OSes are never subtracted from each other.
"""
import codecs
import hashlib
import json
from time import perf_counter, thread_time
from uuid import UUID

import httpx
import staging as s

G = next(c for c in s.CORPUS if c.code == "G")
ERRORS = {"NONE", "TIMEOUT", "NETWORK_ERROR", "HTTP_ERROR", "STREAM_INVALID", "QUALITY_FAIL", "USAGE_INVALID",
          "PARITY_FAIL", "HARNESS_FAILED", "GATEWAY_STREAM_ERROR", "CLIENT_DISCONNECT"}
PARSER_CODES = {"NONE", "LIMIT", "UTF8_INVALID", "SSE_INVALID", "JSON_INVALID", "MODEL_INVALID", "DELTA_INVALID",
                "USAGE_INVALID", "AFTER_DONE", "INCOMPLETE"}
NAMES = {
    "DIRECT_CLIENT": ("request_start", "request_body_sent", "provider_headers_received", "first_provider_byte_received",
                      "first_complete_SSE_event_received", "first_content_delta_received", "final_event_received"),
    "SIRIUSX_CLIENT": ("client_request_start", "client_request_body_sent", "client_headers_received", "first_client_byte_received",
                       "first_complete_SSE_event_received", "first_content_delta_received", "final_client_event"),
    "SIRIUSX_SERVER": ("SiriusX_request_received", "provider_request_sent", "provider_headers_received", "first_upstream_byte_received",
                       "first_complete_SSE_event_parsed", "first_content_delta_parsed", "final_upstream_event"),
}
EXTRA_NAMES = {"request_body_received", "provider_request_started", "first_client_byte_forwarded", "final_client_event",
               "stream_completed", "timeout_error", "upstream_stream_closed"}


def known_payload(payload):
    """Only exact G or the already-defined public cache trial template."""
    if payload == G.payload(s.MODEL, stream=True):
        return True
    try:
        prefix = payload["messages"][0]["content"]
        first, rest = prefix.split(".\n", 1)
        parts = first.split(" ")
        assert len(parts) == 4 and parts[:2] == ["Synthetic", "trial"] and parts[3] in {"direct", "sirius"}
        UUID(parts[2])
        assert rest == s.CORPUS[1].messages[0]["content"]
        case = s.Case("K", ({"role": "system", "content": prefix}, s.CORPUS[1].messages[1]), "READY")
        return payload == case.payload(s.MODEL, stream=True)
    except Exception:
        return False


def outbound_metadata(request):
    # No hash of unknown/customer content, no arbitrary URL/header/model values.
    if str(request.url) not in {s.PROVIDER_ENDPOINT, s.GATEWAY_ENDPOINT}:
        raise s.StagingStop("PARITY_FAIL")
    body = request.content
    if len(body) > 12000:
        raise s.StagingStop("PARITY_FAIL")
    try:
        data = json.loads(body)
        assert known_payload(data)
        canonical = httpx.Request("POST", s.PROVIDER_ENDPOINT, json=data).content
        assert body == canonical
        headers = {name: request.headers[name] for name in ("content-type", "accept", "accept-encoding")}
        assert headers == {"content-type": "application/json", "accept": "text/event-stream", "accept-encoding": "identity"}
    except Exception:
        raise s.StagingStop("PARITY_FAIL") from None
    return {"sha256": hashlib.sha256(body).hexdigest(), "byte_length": len(body), "semantic_payload_matches": True,
            "canonical_bytes_match": True, "model": s.MODEL, "stream": True, "tools_present": False,
            "response_format_present": False, "provider_endpoint": s.PROVIDER_ENDPOINT, "non_secret_headers": headers}


class Probe:
    def __init__(self, role, clock=perf_counter):
        if role not in NAMES:
            raise s.StagingStop("HARNESS_FAILED")
        self.role, self.clock = role, clock
        self.names = NAMES[role]
        self.timestamps = {name: None for name in set(self.names) | EXTRA_NAMES}
        self.outbound = None
        self.http_status = None
        self.error = "NONE"
        self.frame = Framing(self)
        self.mark(self.names[0])

    def mark(self, name, *, last=False):
        if name not in self.timestamps:
            raise s.StagingStop("HARNESS_FAILED")
        if last or self.timestamps[name] is None:
            self.timestamps[name] = self.clock()

    def fail(self, code):
        self.error = code if code in ERRORS else "HARNESS_FAILED"
        self.mark("timeout_error")

    async def transport_trace(self, event, info):
        # httpcore trace info may carry sensitive values. Never inspect/store it.
        if event.endswith("send_request_body.complete"):
            self.mark(self.names[1])
        elif event.endswith("receive_response_headers.complete"):
            self.mark(self.names[2])
        elif event.endswith("receive_response_body.failed"):
            self.fail("GATEWAY_STREAM_ERROR" if self.role == "SIRIUSX_SERVER" else "NETWORK_ERROR")

    def metadata(self):
        stamps = dict(self.timestamps)
        start = stamps[self.names[0]]
        offsets = {name: None if value is None else (value - start) * 1000 for name, value in stamps.items()}
        pairs = {"body_send_to_headers": (self.names[1], self.names[2]), "headers_to_first_byte": (self.names[2], self.names[3]),
                 "first_byte_to_first_SSE_event": (self.names[3], self.names[4]),
                 "first_SSE_event_to_content": (self.names[4], self.names[5]),
                 "content_to_final_event": (self.names[5], self.names[6]),
                 "final_event_to_completion": (self.names[6], "stream_completed")}
        if self.role == "SIRIUSX_SERVER":
            pairs["upstream_byte_to_ASGI_client_handoff"] = (self.names[3], "first_client_byte_forwarded")
            pairs["upstream_final_to_ASGI_client_final"] = (self.names[6], "final_client_event")
        durations = {name: None if stamps[a] is None or stamps[b] is None else (stamps[b] - stamps[a]) * 1000
                     for name, (a, b) in pairs.items()}
        data = {"role": self.role, "clock_domain": "SERVER_MONOTONIC" if self.role == "SIRIUSX_SERVER" else "CLIENT_MONOTONIC",
                "timestamps_monotonic_seconds": stamps, "stage_offsets_ms": offsets, "durations_ms": durations,
                "http_status": self.http_status, "error": self.error, "outbound_request": self.outbound,
                "framing": self.frame.metadata(), "production_SSE_parser": "NOT_APPLICABLE_OPAQUE_BYTE_RELAY"}
        validate_probe(data)
        return data


class Framing:
    def __init__(self, probe):
        self.probe = probe
        self.buffer, self.lines = bytearray(), []
        self.decoder = codecs.getincrementaldecoder("utf-8")("strict")
        self.chunk_sizes, self.partial_lengths = [], []
        self.complete_events, self.total_bytes = 0, 0
        self.events_span_chunks, self.utf8_span_chunks = False, False
        self.done, self.parser_status = False, "NONE"
        self.usage, self.reasoning, self.total = None, None, None
        self.observer_cpu_ms = 0.0
        self._reply = ""
        self._quality_finished = False
        self.synthetic_output_check = "UNKNOWN"
        self.expected_text_present = None

    def feed(self, chunk, on_event=None):
        begin = thread_time()
        if self.total_bytes + len(chunk) > 1_048_576 or len(self.chunk_sizes) >= 4096:
            self.parser_status = "LIMIT"
            return
        self.total_bytes += len(chunk)
        self.chunk_sizes.append(len(chunk))
        if chunk:
            self.probe.mark(self.probe.names[3])
        if self.buffer or self.lines:
            self.events_span_chunks = True
        if self.decoder.getstate()[0]:
            self.utf8_span_chunks = True
        try:
            self.decoder.decode(chunk, final=False)  # Discard decoded text immediately.
        except UnicodeError:
            self.parser_status = "UTF8_INVALID"
        self.buffer.extend(chunk)
        try:
            while b"\n" in self.buffer:
                line, _, remaining = self.buffer.partition(b"\n")
                self.buffer = bytearray(remaining)
                line = bytes(line).removesuffix(b"\r")
                if not line:
                    if self.lines:
                        event = b"\n".join(self.lines).decode("utf-8", errors="strict")
                        self.lines.clear()
                        self.complete_events += 1
                        self.probe.mark(self.probe.names[4])
                        if self.done:
                            self.parser_status = "AFTER_DONE"
                        elif event == "[DONE]":
                            self.done = True
                            self.probe.mark(self.probe.names[6])
                        else:
                            data = json.loads(event)
                            self._event(data)
                            if on_event is not None:
                                on_event(data)  # Active-call quality check, never persisted.
                elif line.startswith(b"data:"):
                    self.lines.append(line[5:].removeprefix(b" "))
                elif not line.startswith((b":", b"event:", b"id:", b"retry:")):
                    self.parser_status = "SSE_INVALID"
        except UnicodeError:
            self.parser_status = "UTF8_INVALID"
        except Exception:
            self.parser_status = "JSON_INVALID"
        self.partial_lengths.append(len(self.buffer) + sum(len(line) for line in self.lines))
        self.observer_cpu_ms += (thread_time() - begin) * 1000

    def _event(self, data):
        if type(data) is not dict or data.get("model") != s.MODEL:
            self.parser_status = "MODEL_INVALID"
            return
        choices = data.get("choices", [])
        if type(choices) is not list or len(choices) > 1:
            self.parser_status = "DELTA_INVALID"
            return
        for choice in choices:
            delta = choice.get("delta", {})
            if type(delta) is not dict or delta.get("content") is not None and type(delta["content"]) is not str:
                self.parser_status = "DELTA_INVALID"
                return
            if delta.get("content"):
                self.probe.mark(self.probe.names[5])
                self._reply += delta["content"]
                if len(self._reply) > 12000:
                    self.parser_status = "LIMIT"
        if data.get("usage") is not None:
            try:
                if self.usage is not None:
                    raise ValueError()
                self.usage = s.checked_usage(data)
                self.total = data["usage"]["total_tokens"]
                self.reasoning = data["usage"].get("reasoning_tokens", data["usage"].get("completion_tokens_details", {}).get("reasoning_tokens"))
            except Exception:
                self.parser_status = "USAGE_INVALID"

    def finish(self):
        try:
            self.decoder.decode(b"", final=True)
        except UnicodeError:
            self.parser_status = "UTF8_INVALID"
        if (self.buffer or self.lines or not self.done) and self.parser_status == "NONE":
            self.parser_status = "INCOMPLETE"
        if not self._quality_finished:
            outbound = self.probe.outbound
            if outbound is not None and self.done and self.parser_status == "NONE":
                expected = G.expected if outbound["byte_length"] == 272 else "READY"
                self.synthetic_output_check = "PASS" if self._reply.strip() == expected else "FAIL"
                self.expected_text_present = expected in self._reply
            self._reply = ""
            self._quality_finished = True
        self.buffer.clear()
        self.lines.clear()

    def metadata(self):
        return {"network_chunk_count": len(self.chunk_sizes), "network_chunk_sizes_bytes": list(self.chunk_sizes),
                "total_bytes": self.total_bytes, "partial_buffer_lengths_bytes": list(self.partial_lengths),
                "complete_SSE_events": self.complete_events, "event_boundaries_span_chunks": self.events_span_chunks,
                "UTF8_codepoints_span_chunks": self.utf8_span_chunks, "terminator_DONE_observed": self.done,
                "parser_status": self.parser_status, "observer_parse_cpu_ms": self.observer_cpu_ms,
                "synthetic_output_check": self.synthetic_output_check, "expected_text_present": self.expected_text_present}


def validate_probe(data):
    """Reject free-form strings, extra fields, nested content and invalid numbers."""
    try:
        assert set(data) == {"role", "clock_domain", "timestamps_monotonic_seconds", "stage_offsets_ms", "durations_ms",
                             "http_status", "error", "outbound_request", "framing", "production_SSE_parser"}
        assert data["role"] in NAMES and data["error"] in ERRORS
        assert data["clock_domain"] == ("SERVER_MONOTONIC" if data["role"] == "SIRIUSX_SERVER" else "CLIENT_MONOTONIC")
        allowed = set(NAMES[data["role"]]) | EXTRA_NAMES
        assert set(data["timestamps_monotonic_seconds"]) == set(data["stage_offsets_ms"]) == allowed
        durations = {"body_send_to_headers", "headers_to_first_byte", "first_byte_to_first_SSE_event",
                     "first_SSE_event_to_content", "content_to_final_event", "final_event_to_completion"}
        if data["role"] == "SIRIUSX_SERVER":
            durations |= {"upstream_byte_to_ASGI_client_handoff", "upstream_final_to_ASGI_client_final"}
        assert set(data["durations_ms"]) == durations
        import math
        for mapping in (data["timestamps_monotonic_seconds"], data["stage_offsets_ms"], data["durations_ms"]):
            assert all(value is None or type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in mapping.values())
        f = data["framing"]
        framing_keys = {"network_chunk_count", "network_chunk_sizes_bytes", "total_bytes", "partial_buffer_lengths_bytes",
                          "complete_SSE_events", "event_boundaries_span_chunks", "UTF8_codepoints_span_chunks",
                          "terminator_DONE_observed", "parser_status", "observer_parse_cpu_ms"}
        assert set(f) in [framing_keys, framing_keys | {"synthetic_output_check", "expected_text_present"}]
        assert f.get("synthetic_output_check", "UNKNOWN") in {"PASS", "FAIL", "UNKNOWN"}
        assert f.get("expected_text_present") is None or type(f["expected_text_present"]) is bool
        assert f["parser_status"] in PARSER_CODES
        assert len(f["network_chunk_sizes_bytes"]) == f["network_chunk_count"] <= 4096
        assert len(f["partial_buffer_lengths_bytes"]) <= f["network_chunk_count"]
        for values in (f["network_chunk_sizes_bytes"], f["partial_buffer_lengths_bytes"]):
            assert type(values) is list and all(type(n) is int and 0 <= n <= 1_048_576 for n in values)
        assert sum(f["network_chunk_sizes_bytes"]) == f["total_bytes"] <= 1_048_576
        assert type(f["complete_SSE_events"]) is int and 0 <= f["complete_SSE_events"] <= 1_048_576
        for name in ("event_boundaries_span_chunks", "UTF8_codepoints_span_chunks", "terminator_DONE_observed"):
            assert type(f[name]) is bool
        assert type(f["observer_parse_cpu_ms"]) in (int, float) and math.isfinite(f["observer_parse_cpu_ms"]) and f["observer_parse_cpu_ms"] >= 0
        assert data["http_status"] is None or type(data["http_status"]) is int and 100 <= data["http_status"] <= 599
        assert data["production_SSE_parser"] == "NOT_APPLICABLE_OPAQUE_BYTE_RELAY"
        outbound = data["outbound_request"]
        if outbound is not None:
            assert set(outbound) == {"sha256", "byte_length", "semantic_payload_matches", "canonical_bytes_match", "model", "stream",
                                     "tools_present", "response_format_present", "provider_endpoint", "non_secret_headers"}
            assert type(outbound["sha256"]) is str and len(outbound["sha256"]) == 64 and set(outbound["sha256"]) <= set("0123456789abcdef")
            assert type(outbound["byte_length"]) is int and 0 < outbound["byte_length"] <= 12000
            assert outbound["model"] == s.MODEL and outbound["provider_endpoint"] == s.PROVIDER_ENDPOINT
            assert outbound["stream"] is True and outbound["tools_present"] is False and outbound["response_format_present"] is False
            assert outbound["semantic_payload_matches"] is True and outbound["canonical_bytes_match"] is True
            assert outbound["non_secret_headers"] == {"content-type": "application/json", "accept": "text/event-stream", "accept-encoding": "identity"}
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None
