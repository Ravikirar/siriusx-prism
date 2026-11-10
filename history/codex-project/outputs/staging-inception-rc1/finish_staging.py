# ruff: noqa: BLE001 -- Fixed errors only; do not expose credential/payload exceptions.
"""User-authorized completion, using the same Linux client runtime for both routes.

Preserves previous journals. At most two attempts per step, with shared reserves
and pacing. Never retries privacy, quality, schema or request parity failures.
"""
import argparse
import asyncio
import getpass
import json
import logging
import math
import os
from pathlib import Path
from time import perf_counter

import checkpoint_investigation as ci
import dashboard
import g_stream_investigation as g
import staging as s

ROOT = s.ROOT / "run/completion-20260927"
SOURCE = ROOT
STAGES = {"connect_tcp.started", "connect_tcp.complete", "connect_tcp.failed", "start_tls.started", "start_tls.complete",
          "start_tls.failed", "send_request_headers.started", "send_request_headers.complete", "send_request_headers.failed",
          "send_request_body.started", "send_request_body.complete", "send_request_body.failed",
          "receive_response_headers.started", "receive_response_headers.complete", "receive_response_headers.failed"}
BASE_OBSERVE = g.observe
MAX_ATTEMPTS = 2


def retryable(record):
    return record["error"] in {"NETWORK_ERROR", "TIMEOUT"} or (
        record["error"] == "HTTP_ERROR" and record["client_probe"]["http_status"] in {502, 503, 504})


def validate_attempts(entries):
    try:
        assert type(entries) is list and len(entries) <= 20
        for n, entry in enumerate(entries):
            assert set(entry) == {"attempt_order", "step", "attempt_for_step", "record", "transport_stage_offsets_ms"}
            assert entry["attempt_order"] == n + 1
            assert type(entry["step"]) is int and 1 <= entry["step"] <= 10
            assert type(entry["attempt_for_step"]) is int and 1 <= entry["attempt_for_step"] <= MAX_ATTEMPTS
            g.validate_record(entry["record"])
            assert entry["record"]["request_order"] == entry["step"]
            assert set(entry["transport_stage_offsets_ms"]) == STAGES
            assert all(v is None or type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 100000
                       for v in entry["transport_stage_offsets_ms"].values())
    except Exception:
        raise s.StagingStop("HARNESS_FAILED") from None
    return entries


def prepare(root=ROOT):
    root = Path(root)
    if (root / "checkpoint.json").exists():
        return g.load(root)
    s.verify_release()
    config = s.load_config()
    ledger = s.initialize_ledger(config, s.ROOT / "run")
    prefix = []
    if Path(root) != SOURCE:
        _previous_checkpoint, previous_state = g.load(SOURCE)
        assert previous_state["status"] == "STOPPED" and previous_state["stop_reason"] == "QUALITY_FAIL"
        prefix = previous_state["observations"][:-1]
        assert all(r["error"] == "NONE" for r in prefix)
    maximum = ci.admission(config, ledger, (len(g.PLAN) - len(prefix)) * MAX_ATTEMPTS)
    prior, _ = g.load()
    checkpoint = {"kind": "EXPLICIT_G_STREAM_PATH_INVESTIGATION", "plan": g.PLAN, "trial": prior["trial"],
                  "initial_attempts": ledger.attempts, "initial_charged_or_reserved_usd": str(ledger.charged),
                  "maximum_new_reserved_usd": str(maximum)}
    ci.atomic_json(root / "checkpoint.json", checkpoint)
    historical = dashboard.dashboard_data()
    # Reused successes must appear only once in the dashboard observations.
    retained = [s.Receipt(**r) for r in historical["requests"] if not any(
        r["case"] == p["case"] and r["route"] == p["route"] and r["stream"] and
        r["total_latency_ms"] == p["wall_clock_latency_ms"] for p in prefix)]
    ci.atomic_json(root / "previous-metrics.json", s.summary(retained, historical["phase"], historical["stop_reason"]))
    (root / "previous-report.md").write_text((s.ROOT / "STAGING_REPORT_RC1.md").read_text(encoding="utf-8"), encoding="utf-8")
    ci.atomic_json(root / "state.json", {"status": "READY", "next_step": len(prefix), "stop_reason": "NONE", "observations": prefix,
        "expected_attempts": ledger.attempts, "expected_charged_or_reserved_usd": str(ledger.charged)})
    ci.atomic_json(root / "attempts.json", [])
    return g.load(root)


async def observe_bounded(client, config, ledger, item, trial, key, order):
    entries = validate_attempts(ci.read_json(ROOT / "attempts.json"))
    for number in range(1, MAX_ATTEMPTS + 1):
        stages = dict.fromkeys(STAGES)

        async def request_hook(request, stages=stages):
            if request.method != "POST":
                return
            original = request.extensions["trace"]
            base = original.__self__.timestamps[original.__self__.names[0]]

            async def trace(event, info):
                # Never inspect info: it may contain request headers or exceptions.
                suffix = ".".join(event.split(".")[-2:])
                if suffix in stages and stages[suffix] is None:
                    stages[suffix] = (perf_counter() - base) * 1000
                await original(event, info)

            request.extensions["trace"] = trace

        client.event_hooks["request"].append(request_hook)
        try:
            record = await BASE_OBSERVE(client, config, ledger, item, trial, key, order)
        finally:
            client.event_hooks["request"].remove(request_hook)
        entry = {"attempt_order": len(entries) + 1, "step": order, "attempt_for_step": number,
                 "record": record, "transport_stage_offsets_ms": stages}
        entries.append(entry)
        ci.atomic_json(ROOT / "attempts.json", validate_attempts(entries))
        if record["error"] == "NONE" or not retryable(record) or number == MAX_ATTEMPTS:
            return record
        print(json.dumps({"diagnostic_retry": number, "route": item["route"], "case": item["case"],
                          "error": record["error"], "failed_reservation_retained": True}), flush=True)
        await asyncio.sleep(config["minimum_request_interval_seconds"])
    raise s.StagingStop("HARNESS_FAILED")


def finalize(root=ROOT):
    _checkpoint, state = g.load(root)
    result = ci.read_json(Path(root) / "conclusions.json")
    attempts = validate_attempts(ci.read_json(Path(root) / "attempts.json"))
    retries = sum(e["attempt_for_step"] > 1 for e in attempts)
    result.update(new_attempts=len(attempts), diagnostic_retries=retries, automatic_retries=retries,
                  maximum_attempts_per_step=MAX_ATTEMPTS, client_runtime="FROZEN_IMAGE_LINUX",
                  investigation_complete=state["status"] == "COMPLETE")
    ci.atomic_json(Path(root) / "conclusions.json", result)
    report_path = s.ROOT / "STAGING_REPORT_RC1.md"
    report = report_path.read_text(encoding="utf-8")
    report = report.replace("| Automatic retries | NONE |", f"| External bounded transient retries | {retries}; maximum one retry per step |")
    report = report.replace("No retries were added.", "The latest user instruction authorizes bounded external transient retries; the native gateway still never retries.")
    report = report.replace("Windows client and Linux server", "Linux client and Linux server processes")
    report += "\n## Completion method and retained history\n\n"
    report += ("Both DIRECT and SiriusX calls used the same frozen-image Linux client, with identical request parameters. "
        "The previous Windows connection failure is retained and its cause is not claimed resolved. "
        "The earlier 30-second SiriusX timeout was not reproduced if this run passed; its historical cause remains UNKNOWN. "
        "No old checkpoint or reservation was reset. The original successful partner is retained in the previous report. "
        f"This completion dispatched {len(attempts)} calls, including {retries} bounded transient retries. "
        "Each failed/unknown call retains its full reservation. Privacy/quality/parity failures are never retried. "
        "Production timeout, frozen runtime and optimization settings are unchanged.\n\n")
    relative_root = Path(root).relative_to(s.ROOT).as_posix()
    report += f"[Every attempt and transport stage]({relative_root}/attempts.json); [checkpoint]({relative_root}/state.json); [retained previous report]({relative_root}/previous-report.md).\n"
    report_path.write_text(report, encoding="utf-8")
    print(json.dumps(result), flush=True)
    return result


def main():
    global ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--continue-completion", action="store_true")
    args = parser.parse_args()
    if args.continue_completion:
        ROOT = s.ROOT / "run/completion-verified"
    logging.disable(logging.CRITICAL)
    key, acquired, lock = None, False, s.ROOT / "run.lock"
    try:
        checkpoint, state = prepare(ROOT) if args.prepare else g.load(ROOT)
        if args.prepare:
            print(json.dumps({"prepared_steps": len(g.PLAN) - state["next_step"], "maximum_new_attempts": (len(g.PLAN) - state["next_step"]) * MAX_ATTEMPTS,
                              "maximum_reserved_usd": checkpoint["maximum_new_reserved_usd"], "real_requests": 0}))
            return 0
        if state["status"] != "READY" or not os.isatty(0) or (s.ROOT.parent / "staging-rc1/run.lock").exists():
            raise s.StagingStop("HARNESS_FAILED")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        acquired = True
        key = getpass.getpass("Inception completion key (hidden): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise s.StagingStop("HARNESS_FAILED")
        g.observe = observe_bounded  # External harness only, never application callbacks.
        code = asyncio.run(g.run(key, ROOT))
        finalize(ROOT)
        return code
    except (Exception, KeyboardInterrupt):
        print("COMPLETION_STOPPED: Journal and reservations retained; no uncertain replay.", flush=True)
        return 2
    finally:
        g.observe = BASE_OBSERVE
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
