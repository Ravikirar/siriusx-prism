"""Bounded NO_OP accounting investigation; no optimization or gate override."""
from decimal import Decimal
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4
import argparse
import getpass
import json
import logging
import os
import sys
import httpx
import staging as s

ORDER = ("DIRECT", "SIRIUSX") * 3
CASE = next(case for case in s.CORPUS if case.code == "B")
CLASSIFICATIONS = {"INCOMPLETE_DIAGNOSTIC", "INPUT_USAGE_VARIES_WITHIN_ROUTE",
                   "ROUTE_CORRELATED_INPUT_USAGE", "MISMATCH_NOT_REPRODUCED"}


def classify(records):
    for record in records:
        s.metadata(record)
    if len(records) != 6 or tuple(r.route for r in records) != ORDER or any(
            r.case != "B" or r.stream or r.evaluator_result != "PASS" or r.error != "NONE"
            or r.input_tokens is None for r in records):
        return "INCOMPLETE_DIAGNOSTIC"
    direct = {r.input_tokens for r in records if r.route == "DIRECT"}
    gateway = {r.input_tokens for r in records if r.route == "SIRIUSX"}
    if len(direct) != 1 or len(gateway) != 1:
        return "INPUT_USAGE_VARIES_WITHIN_ROUTE"
    return "MISMATCH_NOT_REPRODUCED" if direct == gateway else "ROUTE_CORRELATED_INPUT_USAGE"


def admission(config, ledger):
    reserve = s.provider_cost(config, config["maximum_context_tokens"], 0, 128)
    if ledger.attempts + 6 > config["maximum_requests"] or ledger.charged + 6 * reserve > Decimal(
            config["total_spend_ceiling_usd"]) or reserve > Decimal(config["per_request_spend_ceiling_usd"]):
        raise s.StagingStop("CAP_REACHED")
    return reserve * 6


def diagnostic_report(records, ledger, reason, byte_checks):
    classification = classify(records)
    if reason not in s.ERRORS or any(type(check) is not bool for check in byte_checks):
        raise s.StagingStop("HARNESS_FAILED")
    return {
        "gate": "NOT_PASSED", "kind": "NO_OP_INPUT_USAGE_DIAGNOSTIC",
        "provider": "INCEPTION", "model": s.MODEL, "case": "B",
        "classification": classification, "stop_reason": reason,
        "request_count": len(records), "cumulative_attempts": ledger.attempts,
        "cumulative_charged_or_reserved_usd": str(ledger.charged),
        "outgoing_request_bytes_match_synthetic_reference": bool(byte_checks) and all(byte_checks),
        "request_byte_checks": len(byte_checks),
        "direct_accept_matches_gateway": True,
        "direct_input_counts": [r.input_tokens for r in records if r.route == "DIRECT"],
        "gateway_input_counts": [r.input_tokens for r in records if r.route == "SIRIUSX"],
        "requests": [s.metadata(r) for r in records],
        "optimizer_saving_claimed": False, "parity_gate_cleared": False,
        "limitation": "Small diagnostic sample; reported usage variation does not establish root cause. The prior parity failure and full staging gate remain unresolved."
    }


def run(key, *, budget_output=s.ROOT / "run", diagnostic_root=s.ROOT / "run/parity-diagnostics"):
    logging.disable(logging.CRITICAL)
    s.verify_release()
    config = s.load_config()
    budget_output = Path(budget_output)
    budget_output.mkdir(parents=True, exist_ok=True)
    ledger = s.initialize_ledger(config, budget_output)
    admission(config, ledger)  # Require capacity for the entire six-call batch.
    output = Path(diagnostic_root) / str(uuid4())
    output.mkdir(parents=True, exist_ok=False)
    byte_checks = []
    reference = None

    def check_wire(request):
        if request.method == "POST":
            matches = str(request.url) in {s.PROVIDER_ENDPOINT, s.GATEWAY_ENDPOINT} and request.content == reference
            byte_checks.append(matches)
            if not matches:
                raise s.StagingStop("PARITY_FAIL")

    reason, records, last_dispatch = "NONE", [], None
    try:
        with httpx.Client(timeout=config["provider_timeout_seconds"], trust_env=False, follow_redirects=False,
                          headers={"accept": "application/json"},
                          event_hooks={"request": [check_wire]}) as client:
            s.verify_gateway(client)
            reference = client.build_request("POST", s.PROVIDER_ENDPOINT, json=CASE.payload(s.MODEL)).content
            for route in ORDER:
                if last_dispatch is not None:
                    sleep(max(0, config["minimum_request_interval_seconds"] - (perf_counter() - last_dispatch)))
                s.inherited_budget()  # A changed old ledger stops the diagnostic.
                last_dispatch = perf_counter()
                record = s.request(client, config, ledger, CASE, key, route, output=output)
                records.append(record)
                print(json.dumps({"sample": len(records), "route": route, "input_tokens": record.input_tokens,
                                  "cached_tokens": record.cached_tokens, "quality": record.evaluator_result}), flush=True)
    except s.StagingStop as error:
        reason = str(error)
    except KeyboardInterrupt:
        reason = "HARNESS_FAILED"
    except Exception:
        reason = "HARNESS_FAILED"
    finally:
        key, reference = None, None
    # Failed attempts also have closed-schema receipts. Never load raw bodies.
    receipt_file = output / "requests.jsonl"
    records = [s.Receipt(**json.loads(line)) for line in receipt_file.read_text(encoding="utf-8").splitlines()] if receipt_file.exists() else []
    report = diagnostic_report(records, ledger, reason, byte_checks)
    (output / "diagnostic.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"gate": "NOT_PASSED", "classification": report["classification"],
                      "stop_reason": reason, "samples": len(records), "cumulative_attempts": ledger.attempts,
                      "report": "run/parity-diagnostics/" + output.name + "/diagnostic.json"}), flush=True)
    # Leave original receipts, metrics.json and STAGING_REPORT_RC1.md intact.
    return 2


def main():
    parser = argparse.ArgumentParser(description="Six synthetic Inception usage diagnostic calls; no optimization")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    lock, acquired, key = s.ROOT / "run.lock", False, None
    try:
        s.verify_release()
        config = s.load_config()
        s.inherited_budget()
        ledger = s.SpendLedger(config, s.ROOT / "run/spend-ledger.json")
        maximum = admission(config, ledger)
        if args.check:
            print(json.dumps({"artifact_integrity": "PASSED", "diagnostic_max_requests": 6,
                              "maximum_new_reserved_usd": str(maximum), "real_requests": 0}))
            return 0
        if not sys.stdin.isatty():
            print("LOCAL_HIDDEN_KEY_PROMPT_REQUIRED")
            return 2
        if (s.ROOT.parent / "staging-rc1/run.lock").exists():
            print("OTHER_STAGING_RUN_ACTIVE")
            return 2
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            print("OTHER_STAGING_RUN_ACTIVE")
            return 2
        os.close(fd)
        acquired = True
        key = getpass.getpass("Inception diagnostic key (hidden; never paste in chat): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise s.StagingStop("HARNESS_FAILED")
        return run(key)
    except KeyboardInterrupt:
        print("DIAGNOSTIC_INTERRUPTED: Reservations retained; no retries.")
        return 2
    except Exception:
        print("DIAGNOSTIC_STOPPED: Integrity, configuration, credentials or budget unavailable.")
        return 2
    finally:
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
