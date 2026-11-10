# ruff: noqa: BLE001, S110 -- Fixed metadata only; never log payload exceptions.
"""Explicit G pairs, then unfinished cache trials. Never retries a failed call.

Only fixed public synthetic requests are permitted. Credentials stay in active
memory; persisted journals/probes use closed metadata schemas. RC1 is unchanged.
"""
import argparse
import asyncio
import getpass
import json
import logging
import os
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import checkpoint_investigation as ci
import dashboard
import httpx
import staging as s
from stream_trace import G, Probe, outbound_metadata, validate_probe

ROOT = s.ROOT / "run/g-stream-investigation"
PLAN = ([{"case": "G", "route": route, "repetition": n} for n in range(2) for route in ("DIRECT", "SIRIUSX")] +
        [{"case": code, "route": route, "repetition": n} for code, route in (("K", "DIRECT"), ("L", "SIRIUSX")) for n in range(3)])
CLASSIFICATIONS = {"PROVIDER_FIRST_BYTE_DELAY", "PROVIDER_STREAM_STALL", "SIRIUSX_UPSTREAM_CONNECTION_DELAY",
                   "SSE_BUFFERING_OR_PARSER_DELAY", "CLIENT_FORWARDING_DELAY", "STAGING_HARNESS_TIMEOUT",
                   "PROVIDER_ACCOUNTING_ONLY", "UNKNOWN"}


def prepare(root=ROOT):
    root = Path(root)
    if (root / "state.json").exists():
        return load(root)
    s.verify_release()
    _source, previous = ci.load(s.ROOT / "run/checkpoint-network-permitted")
    if previous["status"] != "STOPPED" or previous["stop_reason"] != "TIMEOUT" or previous["observations"][-1]["case"] != "G":
        raise s.StagingStop("HARNESS_FAILED")
    ledger = s.initialize_ledger(s.load_config(), s.ROOT / "run")
    maximum = ci.admission(s.load_config(), ledger, len(PLAN))
    checkpoint = {"kind": "EXPLICIT_G_STREAM_PATH_INVESTIGATION", "plan": PLAN, "trial": str(uuid4()),
                  "initial_attempts": ledger.attempts, "initial_charged_or_reserved_usd": str(ledger.charged),
                  "maximum_new_reserved_usd": str(maximum)}
    ci.atomic_json(root / "checkpoint.json", checkpoint)
    ci.atomic_json(root / "previous-metrics.json", dashboard.dashboard_data())
    (root / "previous-report.md").write_text((s.ROOT / "STAGING_REPORT_RC1.md").read_text(encoding="utf-8"), encoding="utf-8")
    state = {"status": "READY", "next_step": 0, "stop_reason": "NONE", "observations": [],
             "expected_attempts": ledger.attempts, "expected_charged_or_reserved_usd": str(ledger.charged)}
    ci.atomic_json(root / "state.json", state)
    return load(root)


def validate_record(r):
    try:
        assert set(r) == {"case", "route", "repetition", "request_order", "observation_timeout_seconds", "quality", "error",
                          "wall_clock_latency_ms", "ttft_ms", "prompt_tokens", "cached_input_tokens", "completion_tokens",
                          "reasoning_tokens", "total_tokens", "returned_model_id", "client_probe", "server_probe"}
        assert r["case"] in {"G", "K", "L"} and r["route"] in {"DIRECT", "SIRIUSX"}
        assert type(r["repetition"]) is int and 0 <= r["repetition"] <= 2
        assert type(r["request_order"]) is int and 1 <= r["request_order"] <= 10
        assert r["observation_timeout_seconds"] == (90 if r["case"] == "G" else 30)
        assert r["quality"] in {"PASS", "FAIL", "UNKNOWN"} and r["error"] in s.ERRORS
        assert r["returned_model_id"] in {None, s.MODEL}
        for name in ("prompt_tokens", "cached_input_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
            assert r[name] is None or type(r[name]) is int and 0 <= r[name] <= 10_000_000
        if r["prompt_tokens"] is not None:
            assert r["cached_input_tokens"] <= r["prompt_tokens"]
            assert r["total_tokens"] == r["prompt_tokens"] + r["completion_tokens"]
        for name in ("wall_clock_latency_ms", "ttft_ms"):
            assert r[name] is None or type(r[name]) in (float, int) and 0 <= r[name] <= 100000
        validate_probe(r["client_probe"])
        assert r["client_probe"]["role"] == ("DIRECT_CLIENT" if r["route"] == "DIRECT" else "SIRIUSX_CLIENT")
        if r["server_probe"] is not None:
            validate_probe(r["server_probe"])
            assert r["server_probe"]["role"] == "SIRIUSX_SERVER" and r["route"] == "SIRIUSX"
        if r["error"] == "NONE":
            assert r["quality"] == "PASS" and r["client_probe"]["http_status"] == 200
            assert r["client_probe"]["framing"]["parser_status"] == "NONE"
            assert r["client_probe"]["framing"]["terminator_DONE_observed"]
            assert r["prompt_tokens"] is not None and r["returned_model_id"] == s.MODEL
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None
    return r


def load(root=ROOT):
    try:
        checkpoint, state = ci.read_json(Path(root) / "checkpoint.json"), ci.read_json(Path(root) / "state.json")
        assert set(checkpoint) == {"kind", "plan", "trial", "initial_attempts", "initial_charged_or_reserved_usd", "maximum_new_reserved_usd"}
        assert checkpoint["kind"] == "EXPLICIT_G_STREAM_PATH_INVESTIGATION" and checkpoint["plan"] == PLAN
        UUID(checkpoint["trial"])
        assert set(state) == {"status", "next_step", "stop_reason", "observations", "expected_attempts", "expected_charged_or_reserved_usd"}
        assert state["status"] in {"READY", "IN_FLIGHT", "STOPPED", "COMPLETE"} and state["stop_reason"] in s.ERRORS
        assert type(state["next_step"]) is int and 0 <= state["next_step"] <= len(PLAN)
        assert len(state["observations"]) == state["next_step"]
        for n, r in enumerate(state["observations"]):
            validate_record(r)
            assert {k: r[k] for k in ("case", "route", "repetition")} == PLAN[n] and r["request_order"] == n + 1
            assert r["error"] == "NONE" or state["status"] == "STOPPED" and n == len(state["observations"]) - 1
        assert state["status"] != "COMPLETE" or state["next_step"] == len(PLAN)
        return checkpoint, state
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None


async def fetch_server_probe(client):
    # Metadata polling is not a provider retry. Wait only for cancellation cleanup.
    for _ in range(20):
        response = await client.get("http://127.0.0.1:8183/__staging_trace", timeout=2)
        data = response.json()
        if response.status_code != 200 or set(data) != {"active", "probe"} or type(data["active"]) is not bool:
            raise s.StagingStop("HARNESS_FAILED")
        if not data["active"] and data["probe"] is not None:
            validate_probe(data["probe"])
            return data["probe"]
        await asyncio.sleep(0.1)
    raise s.StagingStop("HARNESS_FAILED")


async def observe(client, config, ledger, item, trial, key, order):
    case = G if item["case"] == "G" else ci.case_for(item, trial)
    payload = case.payload(s.MODEL, stream=True)
    endpoint = s.PROVIDER_ENDPOINT if item["route"] == "DIRECT" else s.GATEWAY_ENDPOINT
    probe = Probe("DIRECT_CLIENT" if item["route"] == "DIRECT" else "SIRIUSX_CLIENT")
    limit = 90 if item["case"] == "G" else 30
    request = client.build_request("POST", endpoint, json=payload, headers={
        "authorization": "Bearer " + key, "accept": "text/event-stream", "accept-encoding": "identity"})
    probe.outbound = outbound_metadata(request)
    request.extensions["trace"] = probe.transport_trace
    request.extensions["timeout"] = {name: limit for name in ("connect", "read", "write", "pool")}
    reserve = ledger.reserve(payload)
    response, text, quality, error, server = None, "", "UNKNOWN", "NONE", None

    def event(data):
        nonlocal text
        for choice in data.get("choices", []):
            content = choice.get("delta", {}).get("content")
            if type(content) is str:
                text += content
                if len(text) > 12000:
                    raise s.StagingStop("STREAM_INVALID")

    async def exchange():
        nonlocal response, quality
        response = await client.send(request, stream=True)
        probe.http_status = response.status_code
        probe.mark(probe.names[2])
        if response.status_code != 200:
            raise s.StagingStop("HTTP_ERROR")
        if response.headers.get("content-type", "").split(";", 1)[0] != "text/event-stream":
            raise s.StagingStop("STREAM_INVALID")
        async for chunk in response.aiter_raw():
            probe.frame.feed(chunk, event)
            if probe.frame.parser_status != "NONE":
                raise s.StagingStop("STREAM_INVALID")
        probe.frame.finish()
        probe.mark("stream_completed")
        if probe.frame.parser_status != "NONE":
            raise s.StagingStop("STREAM_INVALID")
        if probe.frame.usage is None:
            raise s.StagingStop("USAGE_INVALID")
        quality = "PASS" if s.evaluate(case, text, []) else "FAIL"
        if quality != "PASS":
            raise s.StagingStop("QUALITY_FAIL")

    try:
        await asyncio.wait_for(exchange(), timeout=limit)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        error = "TIMEOUT"
    except s.StagingStop as exc:
        error = str(exc)
    except httpx.HTTPError:
        error = "NETWORK_ERROR"
    except Exception:
        error = "HARNESS_FAILED"
    finally:
        wall = (perf_counter() - probe.timestamps[probe.names[0]]) * 1000
        if error != "NONE":
            probe.fail(error)
        request.headers.pop("authorization", None)
        client.cookies.clear()
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), timeout=1)
            except Exception:
                pass
        probe.frame.finish()
        request, response, text, payload, key = (None,) * 5
    if item["route"] == "SIRIUSX":
        try:
            server = await fetch_server_probe(client)
            if error == "NONE" and (server["outbound_request"] != probe.outbound or
                    server["error"] != "NONE" or server["framing"]["parser_status"] != "NONE" or
                    not server["framing"]["terminator_DONE_observed"] or
                    server["framing"]["total_bytes"] != probe.frame.total_bytes):
                error = "PARITY_FAIL"
                probe.fail(error)
        except Exception:
            if error == "NONE":
                error = "HARNESS_FAILED"
                probe.fail(error)
    usage = probe.frame.usage
    if error == "NONE":
        ledger.settle(reserve, s.provider_cost(config, *usage))
    # Failed calls retain their full reserve, even if partial usage was seen.
    times = probe.metadata()["stage_offsets_ms"]
    r = {**item, "request_order": order, "observation_timeout_seconds": limit, "quality": quality, "error": error,
         "wall_clock_latency_ms": wall, "ttft_ms": times[probe.names[5]],
         "prompt_tokens": usage[0] if usage else None, "cached_input_tokens": usage[1] if usage else None,
         "completion_tokens": usage[2] if usage else None, "reasoning_tokens": probe.frame.reasoning,
         "total_tokens": probe.frame.total, "returned_model_id": s.MODEL if usage else None,
         "client_probe": probe.metadata(), "server_probe": server}
    return validate_record(r)


def classify(records):
    """No inferred historical cause from a passing diagnostic or mixed clocks."""
    g = [r for r in records if r["case"] == "G"]
    direct = [r for r in g if r["route"] == "DIRECT"]
    if any(r["ttft_ms"] is not None and r["ttft_ms"] > 30000 for r in direct):
        return "PROVIDER_FIRST_BYTE_DELAY"
    for r in g:
        if r["error"] == "NONE":
            continue
        server = r["server_probe"]
        if server and server["stage_offsets_ms"]["stream_completed"] is not None and server["error"] == "NONE" and r["error"] == "TIMEOUT":
            return "STAGING_HARNESS_TIMEOUT"
        p = server or r["client_probe"]
        first = p["stage_offsets_ms"]["first_upstream_byte_received" if server else "first_provider_byte_received"]
        if first is not None and p["error"] == "TIMEOUT" and not p["framing"]["terminator_DONE_observed"]:
            return "PROVIDER_STREAM_STALL"
    return "UNKNOWN"


def publish(checkpoint, state, root=ROOT):
    records = state["observations"]
    g_pass = len(records) >= 4 and all(r["error"] == "NONE" for r in records[:4])
    cache_pass = len(records) == 10 and all(r["error"] == "NONE" for r in records[4:])
    full = state["status"] == "COMPLETE" and g_pass and cache_pass
    result = {"functional_staging_gate": "PASSED" if full else "BLOCKED", "streaming_G_functional_parity": "PASSED" if g_pass else "BLOCKED",
              "cache_functional_trials": "PASSED" if cache_pass else "UNFINISHED", "streaming_G_classification": classify(records),
              "economic_calibration": "BLOCKED_BY_PROVIDER_ACCOUNTING", "economic_accounting": "UNVERIFIED",
              "new_attempts": len(records), "cumulative_attempts": state["expected_attempts"],
              "cumulative_charged_or_reserved_usd": state["expected_charged_or_reserved_usd"],
              "rc1_changed": False, "optimization_enabled": False, "automatic_retries": 0, "stop_reason": state["stop_reason"]}
    ci.atomic_json(Path(root) / "conclusions.json", result)
    historical = ci.read_json(Path(root) / "previous-metrics.json")
    receipts = [s.Receipt(**r) for r in historical["requests"]]
    for r in records:
        o = ci.Observation(r["case"], r["route"], True, False, 30, r["client_probe"]["http_status"],
            r["wall_clock_latency_ms"], r["ttft_ms"], r["prompt_tokens"], r["cached_input_tokens"], r["completion_tokens"],
            r["reasoning_tokens"], r["total_tokens"], r["returned_model_id"], r["client_probe"]["outbound_request"]["sha256"],
            r["client_probe"]["outbound_request"]["byte_length"], True, r["quality"], r["error"])
        receipts.append(ci.receipt(o, checkpoint["trial"]))
    metrics = s.summary(receipts, "OPTIMIZATION_PHASE_BLOCKED" if full else "NO_OP_PARITY", state["stop_reason"])
    ci.atomic_json(s.ROOT / "run/metrics.json", metrics)
    # Dashboard's controlled/economic gate intentionally remains NOT_PASSED.
    report = "# STAGING_REPORT_RC1\n\nSIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1\n\n"
    report += f"FUNCTIONAL STAGING GATE: {result['functional_staging_gate']}\n\nECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING\n\n"
    table = [("Streaming G root cause", result["streaming_G_classification"]), ("Streaming functional parity", result["streaming_G_functional_parity"]),
             ("Request body parity", "PASSED" if g_pass else "UNRESOLVED"), ("SSE parser status", "External observer only; RC1 opaque byte relay unchanged"),
             ("Cache trials status", result["cache_functional_trials"]), ("Functional staging status", result["functional_staging_gate"]),
             ("Economic calibration status", "BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED"),
             ("Budget used", "$" + state["expected_charged_or_reserved_usd"] + " estimated/reserved of $1"),
             ("Live attempts", str(state["expected_attempts"]) + "/100 cumulative; " + str(len(records)) + " new"),
             ("RC1 changed", "NO"), ("Optimization / deduplication / semantic compression", "DISABLED"), ("Automatic retries", "NONE")]
    report += "| Measurement | Result |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in table) + "\n\n"
    report += "## Stream path and interpretation\n\n"
    if records and records[-1]["error"] != "NONE":
        r = records[-1]
        report += f"This run stopped on {r['route']} {r['case']} with {r['error']} after {r['wall_clock_latency_ms']:.3f} ms. "
        if r["client_probe"]["stage_offsets_ms"][r["client_probe"]["role"] == "DIRECT_CLIENT" and "request_body_sent" or "client_request_body_sent"] is None:
            report += "The transport did not report completion of request-body sending. No body-send completion timestamp may be inferred. "
        if r["client_probe"]["http_status"] is None:
            report += "No provider HTTP status or headers were received. "
        if r["client_probe"]["framing"]["network_chunk_count"] == 0:
            report += "No stream bytes or complete SSE events were observed; the parser was never given stream data. "
        if len(records) == 1 and r["route"] == "DIRECT":
            report += "SiriusX was not invoked. The second route, repeat pair and all six cache trials were not sent. "
        report += "The failed attempt and full reservation remain in the shared ledger. The journal is STOPPED and refuses replay; no automatic retry or continuation occurred. The original gateway was restored separately after this run stopped.\n\n"
    report += "The previous 30-second G timeout lacked path timestamps. A passing repeat cannot prove its cause. UNKNOWN means the historical timeout was not localized; no RC1 defect is established. Current functional checks and historical incident attribution are separate. Two successful identical G pairs are the minimal authorized repeatability check, not a latency guarantee. Only these G calls have an external 90-second total observation deadline. Cache calls retain the external 30-second deadline. RC1 ProviderHTTP timeout remains 30 seconds, with the original frozen policy and callback rules. No retries were added.\n\n"
    report += "An external launcher surrounds the exact frozen image with HTTPX request/response/transport observers and ASGI receive/send observers. No shipped function, allowed callback type, provider endpoint, timeout, request data or authorization logic was replaced. Monotonic clocks are recorded independently on Windows client and Linux server; offsets/durations are computed only within each clock domain. HTTPX read chunks are transport segments, not TCP packet captures. Gateway forwarding timestamps measure completion of ASGI send, not physical network transmission. SSE parsing is solely in the external observer; production has no SSE parser. Observer CPU time is recorded.\n\n"
    report += "| Order | Case | Route | HTTP | First provider/upstream byte ms | First client byte ms | TTFT ms | Completion ms | Quality | Error |\n|---|---|---|---|---|---|---|---|---|---|\n"
    for r in records:
        c, p = r["client_probe"], r["server_probe"]
        upstream = p["stage_offsets_ms"]["first_upstream_byte_received"] if p else c["stage_offsets_ms"]["first_provider_byte_received"]
        clientbyte = c["stage_offsets_ms"]["first_client_byte_received"] if p else None
        values = (r["request_order"], r["case"], r["route"], c["http_status"], upstream, clientbyte, r["ttft_ms"], r["wall_clock_latency_ms"], r["quality"], r["error"])
        report += "| " + " | ".join("UNKNOWN" if v is None else f"{v:.3f}" if type(v) is float else str(v) for v in values) + " |\n"
    report += "\nAll individual monotonic stage timestamps, stage durations, framing counts/sizes, partial buffer lengths, boundary/UTF-8 split flags, terminator status, prepared outbound synthetic-body digest/length and fixed non-secret headers are in [state.json](run/g-stream-investigation/state.json). A client digest describes prepared HTTPX request bytes; it does not prove successful transmission. A server outbound probe is available only if the SiriusX route actually runs. This records no prompt/output text, raw SSE, Authorization values, API keys, cookies or arbitrary exception strings.\n\n"
    report += "## Functional gate\n\n| Check | Evidence/result |\n|---|---|\n"
    for name, value in [("Request parity", "PASS" if g_pass else "UNRESOLVED"), ("Non-stream parity", "PASS (retained prior successes)"),
        ("Stream parity", "PASS: prior A/E/F pairs plus two G pairs" if g_pass else "BLOCKED: G investigation incomplete"),
        ("Tools", "PASS (retained tool-call and tool-result history checks)"), ("Unicode", "PASS: two G pairs" if g_pass else "BLOCKED: G"),
        ("Structured output", "PASS (retained strict F nonstream and stream checks)"), ("Failure handling", "Offline timeout/cancellation/privacy regression evidence; failed live attempts reserved, never replayed"),
        ("Cache functional behavior", "PASS: six unchanged static-prefix calls" if cache_pass else "UNFINISHED")]:
        report += f"| {name} | {value} |\n"
    report += "\n## Economic accounting remains separate\n\n"
    report += "Identical G streaming bodies are compared only with G; cache prefixes K and L differ intentionally by trial/route labels and are not pooled. Counts are recorded unchanged. Cache hits demonstrate provider-reported reuse, not reconciled billing. No fixed token offset, normalized usage, optimizer savings or promotional-credit charge is claimed. Target-rate ledger estimates are not invoices. The dashboard retains its wider controlled/economic gate as NOT_PASSED and reports zero optimizer tokens avoided/savings.\n\n"
    report += "| Order | Case | Route | Prompt | Cached | Completion | Reasoning | Total | Model | Body bytes | SHA-256 |\n|---|---|---|---|---|---|---|---|---|---|---|\n"
    for r in records:
        o = r["client_probe"]["outbound_request"]
        values = (r["request_order"], r["case"], r["route"], r["prompt_tokens"], r["cached_input_tokens"], r["completion_tokens"],
                  r["reasoning_tokens"], r["total_tokens"], r["returned_model_id"], o["byte_length"], o["sha256"])
        report += "| " + " | ".join("UNKNOWN" if v is None else str(v) for v in values) + " |\n"
    gv = ci.variance([r["prompt_tokens"] for r in records if r["case"] == "G" and r["route"] == "DIRECT" and r["error"] == "NONE"],
                     [r["prompt_tokens"] for r in records if r["case"] == "G" and r["route"] == "SIRIUSX" and r["error"] == "NONE"])
    ci.atomic_json(Path(root) / "G-accounting-variance.json", gv)
    report += "\nG accounting repeatability: [G-accounting-variance.json](run/g-stream-investigation/G-accounting-variance.json). Percentage spread = (max − min)/min × 100. Sample ranges are not confidence intervals. Prior nonstream B and F accounting evidence, preserved successes and previous failed reservations remain in [previous-report.md](run/g-stream-investigation/previous-report.md). Economic accounting and cost-model reliability remain UNVERIFIED. No deployment or optimization was performed.\n"
    (s.ROOT / "STAGING_REPORT_RC1.md").write_text(report, encoding="utf-8")
    return result


async def run(key, root=ROOT):
    logging.disable(logging.CRITICAL)
    checkpoint, state = load(root)
    if state["status"] != "READY":
        raise s.StagingStop("HARNESS_FAILED")
    s.verify_release()
    config = s.load_config()
    ledger = s.initialize_ledger(config, s.ROOT / "run")
    if (ledger.attempts, str(ledger.charged)) != (state["expected_attempts"], state["expected_charged_or_reserved_usd"]):
        raise s.StagingStop("CAP_REACHED")
    ci.admission(config, ledger, len(PLAN))
    last = None
    async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as client:
        response = await client.get("http://127.0.0.1:8183/health/ready")
        trace = await client.get("http://127.0.0.1:8183/__staging_trace")
        if response.status_code != 200 or trace.status_code != 200 or trace.json().get("active") is not False:
            raise s.StagingStop("HARNESS_FAILED")
        try:
            for n in range(state["next_step"], len(PLAN)):
                # Cache trials cannot start unless both G pairs passed.
                if n >= 4 and not all(r["error"] == "NONE" for r in state["observations"][:4]):
                    raise s.StagingStop("HARNESS_FAILED")
                if last is not None:
                    await asyncio.sleep(max(0, config["minimum_request_interval_seconds"] - (perf_counter() - last)))
                s.inherited_budget()
                state["status"] = "IN_FLIGHT"
                ci.atomic_json(Path(root) / "state.json", state)
                last = perf_counter()
                r = await observe(client, config, ledger, PLAN[n], checkpoint["trial"], key, n + 1)
                state["observations"].append(r)
                state["next_step"] = n + 1
                state["expected_attempts"], state["expected_charged_or_reserved_usd"] = ledger.attempts, str(ledger.charged)
                state["status"], state["stop_reason"] = ("READY", "NONE") if r["error"] == "NONE" else ("STOPPED", r["error"])
                if n in (1, 3) and state["observations"][n-1]["client_probe"]["outbound_request"] != r["client_probe"]["outbound_request"]:
                    state["status"], state["stop_reason"] = "STOPPED", "PARITY_FAIL"
                ci.atomic_json(Path(root) / "state.json", state)
                print(json.dumps({"case": r["case"], "route": r["route"], "repetition": r["repetition"], "quality": r["quality"],
                                  "error": r["error"], "wall_ms": round(r["wall_clock_latency_ms"], 3), "attempts": ledger.attempts}), flush=True)
                publish(checkpoint, state, root)
                if state["status"] == "STOPPED":
                    break
            if state["status"] == "READY" and state["next_step"] == len(PLAN):
                state["status"] = "COMPLETE"
        except (Exception, asyncio.CancelledError):
            state["status"], state["stop_reason"] = "STOPPED", "HARNESS_FAILED"
            state["expected_attempts"], state["expected_charged_or_reserved_usd"] = ledger.attempts, str(ledger.charged)
        finally:
            key = None
            ci.atomic_json(Path(root) / "state.json", state)
            result = publish(checkpoint, state, root)
    print(json.dumps(result), flush=True)
    return 0 if state["status"] == "COMPLETE" else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    key, acquired, lock = None, False, s.ROOT / "run.lock"
    try:
        checkpoint, state = prepare() if args.prepare else load()
        if args.prepare:
            print(json.dumps(checkpoint | {"real_requests": 0}), flush=True)
            return 0
        if state["status"] != "READY" or not os.isatty(0) or (s.ROOT.parent / "staging-rc1/run.lock").exists():
            raise s.StagingStop("HARNESS_FAILED")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        acquired = True
        key = getpass.getpass("Inception G diagnostic key (hidden): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise s.StagingStop("HARNESS_FAILED")
        return asyncio.run(run(key))
    except (Exception, KeyboardInterrupt):
        print("G_INVESTIGATION_STOPPED: No automatic retries; reservations retained.", flush=True)
        return 2
    finally:
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
