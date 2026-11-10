"""Synthetic-only checkpoint investigation outside immutable RC1.

No optimizer, retries, credential persistence or provider-usage normalization.
Body digests apply ONLY to this fixed public synthetic corpus, at the external
client's dispatch boundary; they are not a production content fingerprint.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4
import argparse
import asyncio
import getpass
import hashlib
import json
import logging
import os
import statistics
import sys
import httpx
import staging as s
import dashboard
import parity_diagnostic

ROOT = s.ROOT / "run/checkpoint-investigation"
STREAM_CONTINUATION = s.ROOT / "run/checkpoint-stream-continuation"
DIAGNOSTIC = s.ROOT / "run/parity-diagnostics/4dc2718d-8103-4603-86df-a7d56c32ec61/diagnostic.json"
CASES = {case.code: case for case in s.CORPUS}
F_TIMEOUT_SECONDS = 90


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, allow_nan=False)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, path)


def spread(counts):
    if not counts:
        return {"samples": 0, "minimum": None, "maximum": None, "median": None,
                "absolute_spread": None, "percentage_spread_of_minimum": None}
    if any(type(n) is not int or not 0 <= n <= 10_000_000 for n in counts):
        raise s.StagingStop("USAGE_INVALID")
    low, high = min(counts), max(counts)
    return {"samples": len(counts), "minimum": low, "maximum": high,
            "median": statistics.median(counts), "absolute_spread": high - low,
            "percentage_spread_of_minimum": str(Decimal(high - low) * 100 / low) if low else None}


def variance(direct, siriusx):
    a, b = spread(direct), spread(siriusx)
    inside = [a["minimum"] <= n <= a["maximum"] for n in siriusx] if direct else []
    return {"direct": a, "siriusx": b, "siriusx_samples_inside_direct_range": sum(inside),
            "siriusx_samples_outside_direct_range": len(inside) - sum(inside),
            "all_siriusx_values_inside_direct_range": bool(inside) and all(inside),
            "limitation": "Observed sample ranges are not confidence intervals or a proven offset; usage is not normalized."}


def step(code, route, stream=False, repetition=0, diagnostic=False):
    return {"case": code, "route": route, "stream": stream, "repetition": repetition,
            "diagnostic": diagnostic}


def schedule():
    return ([step(c.code, "DIRECT") for c in s.CORPUS] +
            [step(c.code, "SIRIUSX") for c in s.CORPUS] +
            [step(c.code, route, True) for c in (s.CORPUS[0], s.CORPUS[4], s.CORPUS[6], s.CORPUS[7])
             for route in ("DIRECT", "SIRIUSX")] +
            [step(code, route, True, n) for code, route in (("K", "DIRECT"), ("L", "SIRIUSX"))
             for n in range(3)])


def remaining_plan(prior):
    completed = {(r.case, r.route, r.stream) for r in prior if r.evaluator_result == "PASS" and r.error == "NONE"}
    # The explicitly authorized F pair is diagnostic, not an automatic retry.
    return [step("F", "DIRECT", diagnostic=True), step("F", "SIRIUSX", diagnostic=True)] + [
        item for item in schedule() if not (item["case"] == "F" and not item["stream"])
        and (item["case"], item["route"], item["stream"]) not in completed]


def admission(config, ledger, count):
    reserve = s.provider_cost(config, config["maximum_context_tokens"], 0, 128)
    if (ledger.attempts + count > config["maximum_requests"] or
            ledger.charged + count * reserve > Decimal(config["total_spend_ceiling_usd"]) or
            reserve > Decimal(config["per_request_spend_ceiling_usd"])):
        raise s.StagingStop("CAP_REACHED")
    return reserve * count


@dataclass(frozen=True)
class Observation:
    case: str
    route: str
    stream: bool
    diagnostic: bool
    observation_timeout_seconds: int
    http_status: int | None
    wall_clock_latency_ms: float
    ttft_ms: float | None
    prompt_tokens: int | None
    cached_input_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None
    total_tokens: int | None
    returned_model_id: str | None
    outbound_request_body_sha256: str
    outbound_request_byte_length: int
    outbound_bytes_match_synthetic_reference: bool
    quality: str
    error: str


def metadata(record):
    if type(record) is not Observation:
        raise s.StagingStop("HARNESS_FAILED")
    try:
        assert record.case in set(CASES) | {"K", "L"}
        assert record.route in {"DIRECT", "SIRIUSX"}
        assert type(record.stream) is bool and type(record.diagnostic) is bool
        assert record.observation_timeout_seconds == (90 if record.diagnostic else 30)
        assert not record.diagnostic or (record.case == "F" and not record.stream)
        assert record.http_status is None or type(record.http_status) is int and 100 <= record.http_status <= 599
        assert record.returned_model_id in {None, s.MODEL}
        assert record.quality in {"PASS", "FAIL", "UNKNOWN"} and record.error in s.ERRORS
        assert type(record.outbound_bytes_match_synthetic_reference) is bool
        digest = record.outbound_request_body_sha256
        assert type(digest) is str and len(digest) == 64 and set(digest) <= set("0123456789abcdef")
        assert type(record.outbound_request_byte_length) is int and 0 < record.outbound_request_byte_length <= 12000
        for value in (record.wall_clock_latency_ms, record.ttft_ms):
            assert value is None or type(value) in (int, float) and Decimal(str(value)).is_finite() and 0 <= value <= 3_600_000
        for value in (record.prompt_tokens, record.cached_input_tokens, record.completion_tokens,
                      record.reasoning_tokens, record.total_tokens):
            assert value is None or type(value) is int and 0 <= value <= 10_000_000
        if record.prompt_tokens is not None:
            assert record.cached_input_tokens <= record.prompt_tokens
            assert record.total_tokens == record.prompt_tokens + record.completion_tokens
            assert record.reasoning_tokens is None or record.reasoning_tokens <= record.completion_tokens
        if record.error == "NONE":
            assert record.quality == "PASS" and record.http_status == 200
            assert record.returned_model_id == s.MODEL and record.prompt_tokens is not None
            assert record.outbound_bytes_match_synthetic_reference
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None
    return asdict(record)


def read_json(path):
    try:
        if Path(path).stat().st_size > 2_000_000:
            raise ValueError()
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None


def prepare(root=ROOT):
    """Snapshot validated successes and the original direct timeout, no calls."""
    root = Path(root)
    s.verify_release()
    config = s.load_config()
    if (root / "checkpoint.json").exists():
        return load(root)
    if (s.ROOT / "run.lock").exists() or (s.ROOT.parent / "staging-rc1/run.lock").exists():
        raise s.StagingStop("HARNESS_FAILED")
    metrics = dashboard.dashboard_data()
    prior = [s.Receipt(**r) for r in metrics["requests"]]
    status = read_json(s.ROOT / "run/calibration-status.json")
    if (not prior or any(r.error != "NONE" or r.evaluator_result != "PASS" or r.stream for r in prior)
            or status.get("outgoing_body_checks") != len(prior)
            or status.get("outgoing_body_checks_passed") != len(prior)
            or status.get("optimization_enabled") is not False
            or [(r.case, r.route) for r in prior] != [(i["case"], i["route"]) for i in schedule()[:len(prior)]]):
        raise s.StagingStop("HARNESS_FAILED")
    history = [s.Receipt(**json.loads(line)) for line in (s.ROOT / "run/requests.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in history:
        s.metadata(r)
    failure_index = next((n for n in range(len(history) - 1, -1, -1)
                          if history[n].case == "F" and history[n].route == "DIRECT" and history[n].error == "TIMEOUT"), None)
    if failure_index is None or failure_index < 6:
        raise s.StagingStop("HARNESS_FAILED")
    original = history[failure_index - 6:failure_index + 1]
    if [(r.case, r.route, r.error) for r in original] != [
            (c.code, "DIRECT", "NONE" if c.code != "F" else "TIMEOUT") for c in s.CORPUS[:7]]:
        raise s.StagingStop("HARNESS_FAILED")
    diagnostic = read_json(DIAGNOSTIC)
    diagnostic_records = [s.Receipt(**r) for r in diagnostic["requests"]]
    if (parity_diagnostic.classify(diagnostic_records) != "INPUT_USAGE_VARIES_WITHIN_ROUTE"
            or diagnostic.get("request_byte_checks") != 6
            or diagnostic.get("outgoing_request_bytes_match_synthetic_reference") is not True):
        raise s.StagingStop("HARNESS_FAILED")
    ledger = s.initialize_ledger(config, s.ROOT / "run")
    plan = remaining_plan(prior)
    maximum = admission(config, ledger, len(plan))
    checkpoint = {"kind": "SYNTHETIC_CHECKPOINT_INVESTIGATION", "prior_successes": [s.metadata(r) for r in prior],
                  "original_provider_diagnostic_timeout": s.metadata(original[-1]),
                  "original_timeout_run_direct_B": original[1].input_tokens,
                  "six_call_direct_B": [r.input_tokens for r in diagnostic_records if r.route == "DIRECT"],
                  "six_call_siriusx_B": [r.input_tokens for r in diagnostic_records if r.route == "SIRIUSX"],
                  "plan": plan, "cache_trial": str(uuid4()), "initial_attempts": ledger.attempts,
                  "initial_charged_or_reserved_usd": str(ledger.charged), "maximum_new_reserved_usd": str(maximum)}
    atomic_json(root / "previous-metrics.json", metrics)
    # Rebuild reports only from closed metadata, rather than copying free text.
    atomic_json(root / "checkpoint.json", checkpoint)
    atomic_json(root / "state.json", {"status": "READY", "next_step": 0, "stop_reason": "NONE", "observations": [],
                                      "expected_attempts": ledger.attempts, "expected_charged_or_reserved_usd": str(ledger.charged)})
    return load(root)


def load(root=ROOT):
    try:
        checkpoint, state = read_json(Path(root) / "checkpoint.json"), read_json(Path(root) / "state.json")
        assert set(checkpoint) == {"kind", "prior_successes", "original_provider_diagnostic_timeout",
            "original_timeout_run_direct_B", "six_call_direct_B", "six_call_siriusx_B", "plan", "cache_trial",
            "initial_attempts", "initial_charged_or_reserved_usd", "maximum_new_reserved_usd"}
        assert checkpoint["kind"] == "SYNTHETIC_CHECKPOINT_INVESTIGATION"
        UUID(checkpoint["cache_trial"])
        prior = [s.Receipt(**r) for r in checkpoint["prior_successes"]]
        for r in prior:
            s.metadata(r)
            assert r.error == "NONE" and r.evaluator_result == "PASS" and not r.stream
        assert checkpoint["plan"] == remaining_plan(prior)
        failed = s.Receipt(**checkpoint["original_provider_diagnostic_timeout"])
        s.metadata(failed)
        assert failed.case == "F" and failed.route == "DIRECT" and failed.error == "TIMEOUT"
        spread(checkpoint["six_call_direct_B"])
        spread(checkpoint["six_call_siriusx_B"])
        spread([checkpoint["original_timeout_run_direct_B"]])
        assert len(checkpoint["six_call_direct_B"]) == len(checkpoint["six_call_siriusx_B"]) == 3
        assert type(checkpoint["initial_attempts"]) is int and 0 <= checkpoint["initial_attempts"] <= 100
        for field in ("initial_charged_or_reserved_usd", "maximum_new_reserved_usd"):
            assert Decimal(checkpoint[field]).is_finite() and 0 <= Decimal(checkpoint[field]) <= 1
        assert set(state) == {"status", "next_step", "stop_reason", "observations", "expected_attempts", "expected_charged_or_reserved_usd"}
        assert state["status"] in {"READY", "IN_FLIGHT", "STOPPED", "COMPLETE"}
        assert state["stop_reason"] in s.ERRORS
        assert type(state["next_step"]) is int and 0 <= state["next_step"] <= len(checkpoint["plan"])
        assert type(state["expected_attempts"]) is int and checkpoint["initial_attempts"] <= state["expected_attempts"] <= 100
        assert Decimal(state["expected_charged_or_reserved_usd"]).is_finite() and 0 <= Decimal(state["expected_charged_or_reserved_usd"]) <= 1
        observations = [Observation(**r) for r in state["observations"]]
        assert len(observations) == state["next_step"]
        for n, r in enumerate(observations):
            metadata(r)
            item = checkpoint["plan"][n]
            assert (r.case, r.route, r.stream, r.diagnostic) == (item["case"], item["route"], item["stream"], item["diagnostic"])
            assert r.error == "NONE" or state["status"] == "STOPPED" and n == len(observations) - 1
        assert state["status"] != "COMPLETE" or state["next_step"] == len(checkpoint["plan"])
        return checkpoint, state
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None


def prepare_stream_continuation(source=ROOT, destination=STREAM_CONTINUATION):
    """Prepare a separate MANUAL run; never reset the original stopped state."""
    destination = Path(destination)
    if (destination / "checkpoint.json").exists():
        return load(destination)
    checkpoint, failed_state = load(source)
    if (failed_state["status"] != "STOPPED" or failed_state["stop_reason"] != "STREAM_INVALID"
            or failed_state["next_step"] != 10 or len(failed_state["observations"]) != 10):
        raise s.StagingStop("HARNESS_FAILED")
    failed = Observation(**failed_state["observations"][-1])
    if (failed.case, failed.route, failed.stream, failed.error) != ("A", "DIRECT", True, "STREAM_INVALID"):
        raise s.StagingStop("HARNESS_FAILED")
    if any(r["error"] != "NONE" for r in failed_state["observations"][:-1]):
        raise s.StagingStop("HARNESS_FAILED")
    state = dict(failed_state, status="READY", next_step=9, stop_reason="NONE",
                 observations=failed_state["observations"][:-1])
    atomic_json(destination / "checkpoint.json", checkpoint)
    atomic_json(destination / "state.json", state)
    # The failed reservation and cumulative attempt remain in the shared ledger.
    # No network or credential prompt occurs during preparation.
    return load(destination)


def case_for(item, trial):
    if item["case"] in CASES:
        return CASES[item["case"]]
    code = item["case"]
    UUID(trial)
    label = "direct" if code == "K" else "sirius"
    return s.Case(code, ({"role": "system", "content": f"Synthetic trial {trial} {label}.\n" + CASES["B"].messages[0]["content"]},
                        CASES["B"].messages[1]), "READY")


async def wait_exchange(coroutine, seconds):
    # Overall wall-clock deadline, including headers and trickled response bytes.
    return await asyncio.wait_for(coroutine, timeout=seconds)


async def observe(client, config, ledger, item, trial, key):
    case = case_for(item, trial)
    payload = case.payload(s.MODEL, stream=item["stream"])
    endpoint = s.PROVIDER_ENDPOINT if item["route"] == "DIRECT" else s.GATEWAY_ENDPOINT
    request = client.build_request("POST", endpoint, json=payload, headers={
        "authorization": "Bearer " + key, "accept": "application/json", "accept-encoding": "identity"})
    reference = httpx.Request("POST", endpoint, json=payload).content
    digest, length = hashlib.sha256(reference).hexdigest(), len(reference)
    limit = F_TIMEOUT_SECONDS if item["diagnostic"] else config["provider_timeout_seconds"]
    request.extensions["timeout"] = {phase: limit for phase in ("connect", "read", "write", "pool")}
    reserve = ledger.reserve(payload)
    start = perf_counter()
    response, raw, text, tool_calls, usage = None, None, "", [], None
    status, model, ttft, reasoning, total = None, None, None, None, None
    matched, quality, error = False, "UNKNOWN", "NONE"

    async def guard(outgoing):
        nonlocal matched
        matched = str(outgoing.url) == endpoint and outgoing.content == reference
        if not matched:
            raise s.StagingStop("PARITY_FAIL")

    def read_usage(data):
        nonlocal usage, reasoning, total
        usage = s.checked_usage(data)
        counts = data["usage"]
        total = counts["total_tokens"]
        reasoning = counts.get("reasoning_tokens", counts.get("completion_tokens_details", {}).get("reasoning_tokens"))

    def check_model(data):
        nonlocal model
        if data.get("model") != s.MODEL:
            raise s.StagingStop("USAGE_INVALID")
        model = s.MODEL

    async def exchange():
        nonlocal response, raw, text, tool_calls, status, ttft, quality
        response = await client.send(request, stream=True)
        status = response.status_code
        if status != 200:
            raise s.StagingStop("HTTP_ERROR")
        if item["stream"]:
            buffer, done = s.SSEBuffer(), False
            async for chunk in response.aiter_bytes():
                for event in buffer.feed(chunk):
                    if done:
                        raise s.StagingStop("STREAM_INVALID")
                    if event == "[DONE]":
                        done = True
                        continue
                    data = json.loads(event)
                    check_model(data)
                    if data.get("usage") is not None:
                        if usage is not None:
                            raise s.StagingStop("STREAM_INVALID")
                        read_usage(data)
                    choices = data.get("choices", [])
                    if type(choices) is not list or len(choices) > 1:
                        raise s.StagingStop("STREAM_INVALID")
                    for choice in choices:
                        delta = choice.get("delta", {})
                        if type(delta) is not dict:
                            raise s.StagingStop("STREAM_INVALID")
                        content, parts = delta.get("content"), delta.get("tool_calls")
                        if content is not None and type(content) is not str:
                            raise s.StagingStop("STREAM_INVALID")
                        if parts is None:
                            parts = []
                        if type(parts) is not list or len(parts) > 4:
                            raise s.StagingStop("STREAM_INVALID")
                        if (content or parts) and ttft is None:
                            ttft = (perf_counter() - start) * 1000
                        text += content or ""
                        for part in parts:
                            index = part["index"]
                            if type(index) is not int or not 0 <= index <= 3:
                                raise s.StagingStop("STREAM_INVALID")
                            while len(tool_calls) <= index:
                                tool_calls.append({"function": {"name": "", "arguments": ""}})
                            function = part.get("function")
                            if function is None:
                                function = {}
                            if type(function) is not dict:
                                raise s.StagingStop("STREAM_INVALID")
                            for field in ("name", "arguments"):
                                value = function.get(field)
                                if value is not None and type(value) is not str:
                                    raise s.StagingStop("STREAM_INVALID")
                                tool_calls[index]["function"][field] += value or ""
            buffer.finish()
            if not done:
                raise s.StagingStop("STREAM_INVALID")
        else:
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > 1_048_576:
                    raise s.StagingStop("USAGE_INVALID")
            data = json.loads(raw)
            check_model(data)
            read_usage(data)
            if len(data["choices"]) != 1:
                raise s.StagingStop("USAGE_INVALID")
            message = data["choices"][0]["message"]
            text, tool_calls = message.get("content") or "", message.get("tool_calls", [])
        if usage is None:
            raise s.StagingStop("USAGE_INVALID")
        ledger.settle(reserve, s.provider_cost(config, *usage))
        if usage[0] > config["maximum_context_tokens"] or usage[2] > config["maximum_completion_tokens"]:
            raise s.StagingStop("CAP_REACHED")
        quality = "PASS" if s.evaluate(case, text, tool_calls) else "FAIL"
        # Python numeric equality alone would accept 50.0 for an integer schema.
        if case.structured:
            parsed = json.loads(text)
            if type(parsed) is not dict or set(parsed) != {"amount"} or type(parsed["amount"]) is not int:
                quality = "FAIL"
        if case.force_tool and quality == "PASS":
            parsed = json.loads(tool_calls[0]["function"]["arguments"])
            if type(parsed) is not dict or set(parsed) != {"amount"} or type(parsed["amount"]) is not int:
                quality = "FAIL"
        if quality != "PASS":
            raise s.StagingStop("QUALITY_FAIL")

    client.event_hooks["request"].append(guard)
    try:
        await wait_exchange(exchange(), limit)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        error = "TIMEOUT"
    except s.StagingStop as exc:
        error = str(exc)
    except httpx.HTTPError:
        error = "NETWORK_ERROR"
    except Exception:
        error = "STREAM_INVALID" if item["stream"] else "USAGE_INVALID"
    finally:
        wall_ms = (perf_counter() - start) * 1000
        request.headers.pop("authorization", None)
        client.event_hooks["request"].remove(guard)
        client.cookies.clear()
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), timeout=1)
            except Exception:
                pass
        request, response, reference, raw, text, tool_calls, payload, key = (None,) * 8
    result = Observation(item["case"], item["route"], item["stream"], item["diagnostic"], limit,
                         status, wall_ms, ttft, usage[0] if usage else None, usage[1] if usage else None,
                         usage[2] if usage else None, reasoning, total, model, digest, length, matched, quality, error)
    metadata(result)
    return result


def receipt(record, trial):
    item = step(record.case, record.route, record.stream)
    case = case_for(item, trial)
    from siriusx_optimizer.structure import inspect_structure, StructureConfig
    from siriusx_optimizer.tokenization import HeuristicTokenCounter
    estimate = inspect_structure(case.payload(s.MODEL, stream=record.stream), HeuristicTokenCounter(), StructureConfig()).input_tokens
    config = s.load_config()
    cost = s.provider_cost(config, record.prompt_tokens, record.cached_input_tokens, record.completion_tokens) if record.prompt_tokens is not None else None
    prediction = s.provider_cost(config, estimate, 0, 512)
    result = s.Receipt(str(uuid4()), s.timestamp_bucket(), record.case, record.route, "INCEPTION", s.MODEL,
        record.stream, "DIRECT" if record.route == "DIRECT" else "NO_OP",
        "DIRECT_BASELINE" if record.route == "DIRECT" else "NO_MEANINGFUL_SAVING", estimate, False,
        record.prompt_tokens, record.cached_input_tokens, record.completion_tokens, str(cost) if cost is not None else None,
        str(prediction), str(prediction - cost) if cost is not None else None,
        estimate - record.prompt_tokens if record.prompt_tokens is not None else None, "0", None,
        record.ttft_ms, record.wall_clock_latency_ms, record.quality, "NONE",
        "PRESERVED" if record.route == "SIRIUSX" else "UNKNOWN", record.http_status, record.error)
    s.metadata(result)
    return result


def conclusions(checkpoint, state):
    observations = [Observation(**r) for r in state["observations"]]
    prior = [s.Receipt(**r) for r in checkpoint["prior_successes"]]
    f_pair = observations[:2]
    f_pass = len(f_pair) == 2 and all(r.error == "NONE" and r.quality == "PASS" for r in f_pair)
    body_parity = f_pass and len({(r.outbound_request_body_sha256, r.outbound_request_byte_length) for r in f_pair}) == 1
    functional = "PASSED" if state["status"] == "COMPLETE" and body_parity and all(r.error == "NONE" for r in observations) else "NOT_PASSED" if state["status"] == "STOPPED" else "INCOMPLETE"
    direct = checkpoint["six_call_direct_B"] + [checkpoint["original_timeout_run_direct_B"]] + [r.input_tokens for r in prior if r.case == "B" and r.route == "DIRECT"]
    siriusx = checkpoint["six_call_siriusx_B"] + [r.input_tokens for r in prior if r.case == "B" and r.route == "SIRIUSX"] + [r.prompt_tokens for r in observations if r.case == "B" and r.route == "SIRIUSX" and r.error == "NONE"]
    streams = [r for r in observations if r.stream]
    nonstream_passes = {(r.case, r.route) for r in prior if not r.stream and r.error == "NONE"}
    nonstream_passes |= {(r.case, r.route) for r in observations if not r.stream and r.error == "NONE"}
    nonstream_complete = all((c.code, route) in nonstream_passes for c in s.CORPUS for route in ("DIRECT", "SIRIUSX"))
    return {"functional_staging": functional, "economic_accounting": "UNVERIFIED",
            "nonstream_functional_parity": "PASSED" if nonstream_complete and body_parity else "INCOMPLETE",
            "economic_calibration": "BLOCKED_BY_PROVIDER_ACCOUNTING", "optimization_enabled": False,
            "controlled_staging_gate": "NOT_PASSED", "stop_reason": state["stop_reason"],
            "original_timeout_classification": "PROVIDER_DIAGNOSTIC_EVENT_DIRECT_NOT_SIRIUSX",
            "provider_latency": "F_PAIR_PASSED_IN_THIS_SAMPLE" if f_pass and not any(
                r.error == "TIMEOUT" or r.http_status == 504 for r in observations) else "UNRESOLVED",
            "request_body_parity": "PASSED" if body_parity and all(r.outbound_bytes_match_synthetic_reference for r in observations) else "NOT_ESTABLISHED",
            "quality_passes_new": sum(r.quality == "PASS" for r in observations),
            "quality_failures_new": sum(r.quality == "FAIL" for r in observations),
            "validated_streaming_observations": sum(r.error == "NONE" for r in streams),
            "failed_or_unresolved_streaming_observations": sum(r.error != "NONE" for r in streams),
            "cache_trial_observations": sum(r.case in {"K", "L"} for r in observations),
            "streaming": "PASSED" if len(streams) == 14 and all(r.error == "NONE" for r in streams)
                else "DIRECT_OBSERVATION_UNRESOLVED" if any(r.error != "NONE" and r.route == "DIRECT" for r in streams)
                else "PARTIAL" if streams else "NOT_RUN",
            "original_six_call_B_variance": variance(checkpoint["six_call_direct_B"], checkpoint["six_call_siriusx_B"]),
            "expanded_identical_B_variance": variance(direct, siriusx),
            "nonstream_F_variance": variance(
                [r.input_tokens for r in prior if r.case == "F" and r.route == "DIRECT"] +
                [r.prompt_tokens for r in observations if r.case == "F" and r.route == "DIRECT" and not r.stream and r.error == "NONE"],
                [r.input_tokens for r in prior if r.case == "F" and r.route == "SIRIUSX"] +
                [r.prompt_tokens for r in observations if r.case == "F" and r.route == "SIRIUSX" and not r.stream and r.error == "NONE"]),
            "new_attempts": state["expected_attempts"] - checkpoint["initial_attempts"], "cumulative_attempts": state["expected_attempts"],
            "cumulative_charged_or_reserved_usd": state["expected_charged_or_reserved_usd"]}


def publish(checkpoint, state, root=ROOT):
    result = conclusions(checkpoint, state)
    atomic_json(Path(root) / "conclusions.json", result)
    observations = [Observation(**r) for r in state["observations"]]
    prior = [s.Receipt(**r) for r in checkpoint["prior_successes"]]
    # Replace the old nonstream F baseline with the authorized pair; no old
    # response content or completed call is replayed.
    replaced = {(r.case, r.route, r.stream) for r in observations if r.diagnostic}
    records = [r for r in prior if (r.case, r.route, r.stream) not in replaced] + [receipt(r, checkpoint["cache_trial"]) for r in observations]
    phase = "OPTIMIZATION_PHASE_BLOCKED" if state["status"] == "COMPLETE" else "CACHE_MEASUREMENT" if any(r.case in {"K", "L"} for r in observations) else "NO_OP_PARITY"
    reason = "RC1_DEDUPE_ADAPTER_NOT_CONFIGURED" if state["status"] == "COMPLETE" else state["stop_reason"]
    atomic_json(s.ROOT / "run/metrics.json", s.summary(records, phase, reason))
    table = [
        ("Functional parity", result["functional_staging"]), ("Provider latency", result["provider_latency"]),
        ("Nonstream functional parity", result["nonstream_functional_parity"]),
        ("Direct accounting repeatability", "VARIABLE; see ranges below"),
        ("SiriusX accounting repeatability", "VARIABLE; see ranges below"),
        ("Request-body parity", result["request_body_parity"]),
        ("Quality checks", f"{result['quality_passes_new']} new PASS / {result['quality_failures_new']} new FAIL; {len(prior)} prior PASS retained"),
        ("Streaming", result["streaming"]),
        ("Validated streaming observations", result["validated_streaming_observations"]),
        ("Failed/unresolved streaming observations", result["failed_or_unresolved_streaming_observations"]),
        ("Cache-trial observations", result["cache_trial_observations"]),
        ("Budget used", f"{result['cumulative_attempts']}/100 attempts; ${result['cumulative_charged_or_reserved_usd']}/$1 estimated/reserved"),
        ("Economic calibration status", "UNVERIFIED — BLOCKED BY PROVIDER ACCOUNTING"),
        ("Optimization / deduplication / semantic compression", "DISABLED"),
        ("Automatic retries", "NONE"), ("Stop reason", state["stop_reason"])]
    text = "# STAGING_REPORT_RC1\n\n"
    text += f"FUNCTIONAL STAGING: {result['functional_staging']}\n\nECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING\n\nCONTROLLED STAGING GATE: NOT PASSED\n\n"
    text += "| Measurement | Result |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in table) + "\n\n"
    text += "The original 30-second timeout was a DIRECT provider-diagnostic event, before SiriusX handled that case. A later strict run successfully completed direct F and other cases but stopped on an input-count discrepancy; its successful calls are retained. Only the explicitly authorized nonstream F pair has a 90-second external wall-clock observation deadline. All other new observations keep 30 seconds. RC1's upstream timeout remains 30 seconds and can stop a gateway request earlier. No timeout is silently retried. A passing pair describes this sample, not a provider latency guarantee.\n\n"
    text += "The checkpoint investigation stopped on DIRECT streaming A with STREAM_INVALID before its SiriusX pair. The retained metadata does not identify the precise live parser failure. Offline regression reproduced an external-harness bug with nullable tool fields; the harness parser now handles those compatible optional values, preserves partial tool arguments, and still rejects malformed types. This is a plausible cause, not confirmation of what the discarded live response contained. No RC1 code changed. The failed attempt and reservation are retained; any replay requires a separate manual run. The stopped run did not establish overall functional parity; a subsequent manual continuation must complete streaming before it can pass. [Compatible delta field types](https://github.com/openai/openai-python/blob/main/src/openai/types/chat/chat_completion_chunk.py), [Inception streaming contract](https://docs.inceptionlabs.ai/capabilities/streaming).\n\n"
    if Path(root).name == "checkpoint-network-permitted":
        text += "The user approved one manual stream continuation. Its first local dispatch was blocked by the sandbox before receiving an HTTP response (NETWORK_ERROR); an unauthenticated TLS probe failed with PermissionError in that sandbox and passed on the permitted execution path. The blocked dispatch and full reservation remain archived in run/checkpoint-stream-continuation; no provider retry loop was added. The approved continuation ran on the permitted path. Seven stream observations passed: A, E and F on both routes, plus G DIRECT. G SIRIUSX returned HTTP 200 but reached the unchanged 30-second wall-clock deadline without a validated stream or usage. That attempt is retained as TIMEOUT/UNKNOWN and was not retried. The six remaining cache trials were not sent. This does not identify whether provider, network or gateway behavior caused the G timeout; provider-route latency remains unresolved. Full functional staging is NOT PASSED.\n\n"
    text += "Request hashes and lengths cover the external client's dispatched synthetic bodies (direct provider or gateway ingress). The F pair must match byte for byte. They are not live captures of the gateway's internal TLS hop. The unchanged frozen image separately passed 22 mocked upstream byte-preservation checks. SHA-256 is restricted to this explicitly authorized public synthetic corpus; raw bodies, customer content, credentials, outputs and arbitrary returned model strings are not retained. Missing reasoning counts remain unknown, not zero.\n\n"
    text += "## Input accounting for identical nonstream payloads\n\n"
    text += "Percentage spread = (maximum − minimum) / minimum × 100. Different cases, stream modes and synthetic cache-trial prefixes are never pooled. These small observed ranges are not statistical confidence intervals. No fixed offset, normalization or token-saving claim is applied.\n\n"
    for title, key in (("Case B: original six-call diagnostic", "original_six_call_B_variance"),
                       ("Case B: expanded diagnostic plus verified checkpoint samples", "expanded_identical_B_variance"),
                       ("Case F: verified checkpoint and explicit nonstream pair", "nonstream_F_variance")):
        data = result[key]
        text += f"### {title}\n\n| Route | Samples | Minimum | Maximum | Median | Absolute spread | Percentage spread |\n|---|---|---|---|---|---|---|\n"
        for route in ("direct", "siriusx"):
            v = data[route]
            percentage = f"{Decimal(v['percentage_spread_of_minimum']):.4f}%" if v["percentage_spread_of_minimum"] is not None else "UNKNOWN"
            text += f"| {route.upper()} | {v['samples']} | {v['minimum']} | {v['maximum']} | {v['median']} | {v['absolute_spread']} | {percentage} |\n"
        text += f"\nSiriusX samples inside the observed direct range: {data['siriusx_samples_inside_direct_range']}; outside: {data['siriusx_samples_outside_direct_range']}. This does not establish the cause of variation or billing correctness.\n\n"
        if key == "nonstream_F_variance":
            text += "F has only one nonstream SiriusX sample; repeatability on that route cannot be determined. Its count falls outside the two direct observations' range, so overlap seen for B must not be generalized to all requests. The F bodies still matched exactly and quality passed.\n\n"
    text += "## New observation metadata\n\n| Case | Route | Stream | HTTP | Wall ms | TTFT ms | Prompt | Cached | Completion | Reasoning | Total | Returned model | Bytes | SHA-256 | Quality | Error |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    for r in observations:
        values = (r.case, r.route, r.stream, r.http_status, round(r.wall_clock_latency_ms, 3),
                  round(r.ttft_ms, 3) if r.ttft_ms is not None else None, r.prompt_tokens, r.cached_input_tokens,
                  r.completion_tokens, r.reasoning_tokens, r.total_tokens, r.returned_model_id,
                  r.outbound_request_byte_length, r.outbound_request_body_sha256, r.quality, r.error)
        text += "| " + " | ".join("UNKNOWN" if v is None else str(v) for v in values) + " |\n"
    text += "\nReported usage is stored unchanged. Cached tokens and reasoning are subsets of input/output totals, not additional charges. Configured-rate amounts are reservations/estimates, not reconciled invoices or promotional-credit deductions. Provider accounting remains UNVERIFIED. Functional parity may pass independently; it does not clear economics, optimization, dedupe, infrastructure valuation or the final benign-request gate. Frozen RC1 is unchanged and this is not a production-readiness claim.\n"
    (s.ROOT / "STAGING_REPORT_RC1.md").write_text(text, encoding="utf-8")


async def run(key, root=ROOT):
    logging.disable(logging.CRITICAL)
    checkpoint, state = load(root)
    if state["status"] != "READY":
        raise s.StagingStop("HARNESS_FAILED")  # Never replay failed/uncertain dispatches.
    s.verify_release()
    config = s.load_config()
    ledger = s.initialize_ledger(config, s.ROOT / "run")
    if ledger.attempts != state["expected_attempts"] or str(ledger.charged) != state["expected_charged_or_reserved_usd"]:
        raise s.StagingStop("CAP_REACHED")
    admission(config, ledger, len(checkpoint["plan"]) - state["next_step"])
    last = None
    async with httpx.AsyncClient(timeout=config["provider_timeout_seconds"], trust_env=False, follow_redirects=False) as client:
        for path in ("/health/ready", "/version"):
            response = await client.get("http://127.0.0.1:8183" + path)
            if response.status_code != 200 or path == "/version" and response.json().get("version") != "0.1.0-rc.1":
                raise s.StagingStop("HARNESS_FAILED")
        try:
            while state["next_step"] < len(checkpoint["plan"]):
                if last is not None:
                    await asyncio.sleep(max(0, config["minimum_request_interval_seconds"] - (perf_counter() - last)))
                s.inherited_budget()
                if ledger.attempts != state["expected_attempts"]:
                    raise s.StagingStop("CAP_REACHED")
                item = checkpoint["plan"][state["next_step"]]
                state["status"] = "IN_FLIGHT"
                atomic_json(Path(root) / "state.json", state)  # Crash leaves a non-replayable intent.
                last = perf_counter()
                record = await observe(client, config, ledger, item, checkpoint["cache_trial"], key)
                state["observations"].append(metadata(record))
                state["next_step"] += 1
                state["expected_attempts"], state["expected_charged_or_reserved_usd"] = ledger.attempts, str(ledger.charged)
                state["status"], state["stop_reason"] = ("READY", "NONE") if record.error == "NONE" else ("STOPPED", record.error)
                if state["next_step"] == 2 and record.error == "NONE":
                    a, b = state["observations"][:2]
                    if (a["outbound_request_body_sha256"], a["outbound_request_byte_length"]) != (b["outbound_request_body_sha256"], b["outbound_request_byte_length"]):
                        state["status"], state["stop_reason"] = "STOPPED", "PARITY_FAIL"
                atomic_json(Path(root) / "state.json", state)
                publish(checkpoint, state, root)
                print(json.dumps({"case": record.case, "route": record.route, "stream": record.stream,
                                  "result": record.quality, "error": record.error, "attempts": ledger.attempts}), flush=True)
                if state["status"] == "STOPPED":
                    break
            if state["status"] == "READY" and state["next_step"] == len(checkpoint["plan"]):
                state["status"] = "COMPLETE"
        except (Exception, asyncio.CancelledError):
            state["status"], state["stop_reason"] = "STOPPED", "HARNESS_FAILED"
            state["expected_attempts"], state["expected_charged_or_reserved_usd"] = ledger.attempts, str(ledger.charged)
        finally:
            key = None
            atomic_json(Path(root) / "state.json", state)
            publish(checkpoint, state, root)
    print(json.dumps(conclusions(checkpoint, state)), flush=True)
    return 0 if state["status"] == "COMPLETE" else 2


def main():
    parser = argparse.ArgumentParser(description="Explicit synthetic F diagnostic and checkpoint continuation; no retries")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--stream-continuation", action="store_true", help="Separate manually authorized continuation after a corrected external-parser stop")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    lock, acquired, key = s.ROOT / "run.lock", False, None
    try:
        run_root = STREAM_CONTINUATION if args.stream_continuation else ROOT
        checkpoint, state = (prepare_stream_continuation() if args.stream_continuation else prepare()) if args.prepare else load(run_root)
        config = s.load_config()
        s.verify_release()
        s.inherited_budget()
        ledger = s.SpendLedger(config, s.ROOT / "run/spend-ledger.json")
        if state["status"] != "READY" or ledger.attempts != state["expected_attempts"] or str(ledger.charged) != state["expected_charged_or_reserved_usd"]:
            raise s.StagingStop("CAP_REACHED")
        maximum = admission(config, ledger, len(checkpoint["plan"]) - state["next_step"])
        if args.prepare or args.check:
            if not args.stream_continuation:
                publish(checkpoint, state, run_root)
            print(json.dumps({"artifact_integrity": "PASSED", "remaining_maximum_requests": len(checkpoint["plan"]) - state["next_step"],
                              "maximum_new_reserved_usd": str(maximum), "cumulative_attempts": ledger.attempts,
                              "diagnostic_F_external_timeout_seconds": 90, "rc1_timeout_unchanged": True, "real_requests": 0}))
            return 0
        if not sys.stdin.isatty():
            raise s.StagingStop("HARNESS_FAILED")
        if (s.ROOT.parent / "staging-rc1/run.lock").exists():
            raise s.StagingStop("HARNESS_FAILED")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        acquired = True
        key = getpass.getpass("Inception F/checkpoint diagnostic key (hidden; never paste in chat): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise s.StagingStop("HARNESS_FAILED")
        return asyncio.run(run(key, run_root))
    except (Exception, KeyboardInterrupt):
        print("INVESTIGATION_STOPPED: No automatic retry; reservations and checkpoint retained.", flush=True)
        return 2
    finally:
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
