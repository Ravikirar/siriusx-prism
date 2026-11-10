# ruff: noqa: BLE001 -- Never expose exception content or credentials.
"""The unsent SiriusX half of the explicitly requested pair, exactly once.

The stopped DIRECT journal is never reset/replayed. No repeats or cache calls.
"""
import asyncio
import getpass
import json
import logging
import os

import checkpoint_investigation as ci
import g_stream_investigation as g
import httpx
import staging as s

PATH = g.ROOT / "partner-state.json"


async def partner(key):
    checkpoint, original = g.load()
    if original["status"] != "STOPPED" or original["next_step"] != 1 or original["observations"][0]["route"] != "DIRECT":
        raise s.StagingStop("HARNESS_FAILED")
    if PATH.exists():
        raise s.StagingStop("HARNESS_FAILED")  # Intent is never replayed, even after crash.
    s.verify_release()
    config = s.load_config()
    ledger = s.initialize_ledger(config, s.ROOT / "run")
    if (ledger.attempts, str(ledger.charged)) != (original["expected_attempts"], original["expected_charged_or_reserved_usd"]):
        raise s.StagingStop("CAP_REACHED")
    ci.admission(config, ledger, 1)
    state = {"status": "IN_FLIGHT", "observation": None, "expected_attempts": ledger.attempts,
             "expected_charged_or_reserved_usd": str(ledger.charged)}
    async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as client:
        response = await client.get("http://127.0.0.1:8183/__staging_trace")
        if response.status_code != 200 or response.json().get("active") is not False:
            raise s.StagingStop("HARNESS_FAILED")
        ci.atomic_json(PATH, state)
        try:
            record = await g.observe(client, config, ledger, g.PLAN[1], checkpoint["trial"], key, 2)
            if record["client_probe"]["outbound_request"] != original["observations"][0]["client_probe"]["outbound_request"]:
                record["error"] = "PARITY_FAIL"
            state["observation"] = g.validate_record(record)
            state["status"] = "COMPLETE" if record["error"] == "NONE" else "STOPPED"
        except (Exception, asyncio.CancelledError):
            state["status"] = "STOPPED"
        finally:
            key = None
            state["expected_attempts"], state["expected_charged_or_reserved_usd"] = ledger.attempts, str(ledger.charged)
            ci.atomic_json(PATH, state)
    r = state["observation"]
    print(json.dumps({"paired_route": "SIRIUSX", "status": state["status"], "quality": r["quality"] if r else "UNKNOWN",
        "error": r["error"] if r else "HARNESS_FAILED", "wall_ms": round(r["wall_clock_latency_ms"], 3) if r else None,
        "attempts": ledger.attempts, "charged_or_reserved_usd": str(ledger.charged),
        "direct_replayed": False, "repeat_and_cache_calls": 0}), flush=True)
    return 0 if state["status"] == "COMPLETE" else 2


def main():
    logging.disable(logging.CRITICAL)
    key, acquired, lock = None, False, s.ROOT / "run.lock"
    try:
        if PATH.exists() or not os.isatty(0) or (s.ROOT.parent / "staging-rc1/run.lock").exists():
            raise s.StagingStop("HARNESS_FAILED")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        acquired = True
        key = getpass.getpass("Inception unsent G partner key (hidden): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise s.StagingStop("HARNESS_FAILED")
        return asyncio.run(partner(key))
    except (Exception, KeyboardInterrupt):
        print("G_PARTNER_STOPPED: No replay or retries; reservation retained.", flush=True)
        return 2
    finally:
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
