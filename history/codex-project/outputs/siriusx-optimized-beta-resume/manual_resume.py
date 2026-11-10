"""One operator-authorized replacement DIRECT SYN-02, then gated tranche continuation."""
import asyncio
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
WORKSPACE = OUT.parent
for folder in ('siriusx-optimized-beta-resume', 'siriusx-optimized-beta-preflight',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-economics-correction', 'siriusx-beta2-gemini38-profile',
               'siriusx-beta2-integrity-remediation', 'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import calibration
import economics_correction as economics
import live_policy
import live_run
import qualification_run
from accounting import NativeSpendLedger, Operation

ORIGINAL = OUT/'siriusx-optimized-beta-preflight'
RUN = HERE/'run'
PRIOR = Decimal('0.004395')


def verify_checkpoint():
    pinned = json.loads((HERE/'ORIGINAL_EVIDENCE_SHA256.json').read_text(encoding='utf-8'))
    for relative, expected in pinned.items():
        if sha256((WORKSPACE/relative).read_bytes()).hexdigest() != expected:
            raise calibration.Stop('ORIGINAL_EVIDENCE_CHANGED')
    state = json.loads((ORIGINAL/'live-run/state.json').read_text(encoding='utf-8'))
    operations = json.loads((ORIGINAL/'live-run/observer/run/operations.json').read_text(encoding='utf-8'))
    qualified = live_run.qualified_rows()['SYN-02']
    original = qualification_run.prepared(2)
    if (state['stage'] != 'STOPPED' or state['stop_reason'] != 'PROVIDER_PROTOCOL_ERROR'
            or len(state['rows']) != 1 or state['rows'][0]['pair'] != 'SYN-02'
            or state['rows'][0]['optimized'] is not None or len(operations) != 1):
        raise calibration.Stop('ORIGINAL_CHECKPOINT_INVALID')
    operation = operations[0]
    if (operation['pair'] != 'SYN-02' or operation['route'] != 'DIRECT'
            or operation['operation'] != Operation.GENERATION.value
            or operation['body_sha256'] != qualified['original_receipt']['body_sha256']
            or sha256(__import__('native_protocol').encode(original['original'])).hexdigest() != operation['body_sha256']
            or operation['http_status'] is not None or operation['error'] != 'PROVIDER_PROTOCOL_ERROR'
            or not operation['attempted'] or operation['completed'] or Decimal(operation['reserved_usd']) != PRIOR):
        raise calibration.Stop('ORIGINAL_CHECKPOINT_INVALID')
    return operation


def main():
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] not in ([], ['--clipboard']):
        print('MANUAL_CONTINUATION_BLOCKED: INVALID_ARGUMENT', flush=True)
        return 1
    calibration.guard()
    verify_checkpoint()
    if (RUN/'start.lock').exists() or (RUN/'state.json').exists():
        print('MANUAL_CONTINUATION_ALREADY_STARTED: NO REPLAY', flush=True)
        return 1
    RUN.mkdir(exist_ok=True)
    descriptor = os.open(RUN/'start.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', economics.LIMITS)
    supervisor = live_policy.LiveReadySupervisor()
    key = None
    try:
        if Decimal(ledger.snapshot()['lifetime_reserved_usd']) < Decimal('0.37839298'):
            raise calibration.Stop('SPEND_LEDGER_ROLLBACK')
        calibration.admit_campaign(ledger, 12*live_run.RESERVATION)
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        if not supervisor.ready():
            raise calibration.Stop('WORKER_NOT_READY')
        live_run.RUN = RUN
        live_run.REPORT = HERE/'CONTINUATION_REPORT.md'
        live_run.save('prompt-ready.json', dict(ready=True, pid=os.getpid(),
            model='gemini-3.8-flash', maximum_generations=12,
            tranche_subcap_usd=str(live_run.SUBCAP), worker_capacity_ready=True))
        print('Manual SYN-02 DIRECT replacement: one attempt, no retry. Original evidence retained.', flush=True)
        print('If SYN-02 pair passes, remaining five approved workloads follow under existing gates.', flush=True)
        key = (qualification_run.read_clipboard_key() if sys.argv[1:] == ['--clipboard']
               else live_run.hidden_key())
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(live_run.collect(key, ledger, supervisor,
            prior_reservation=PRIOR, stop_on_first_pair_failure=True))
        diagnostics = json.loads((RUN/'diagnostics.json').read_text(encoding='utf-8'))
        first = diagnostics[0] if diagnostics else None
        print(json.dumps(dict(stage=result['stage'], stop_reason=result['stop_reason'],
            matched_pairs_completed=result['matched_pairs_completed'],
            failure_classification=first['failure_classification'] if first else None,
            failure_stage=first['failure_stage'] if first else None,
            exception_type=first['exception_type'] if first else None,
            elapsed_ms=first['elapsed_ms'] if first else None)), flush=True)
        return 0 if result['stage'] == 'PASSED' else 1
    except qualification_run.Stop as error:
        if error.code not in ('CLIPBOARD_HANDOFF_FAILED', 'CLIPBOARD_KEY_INVALID'):
            error_code = 'LOCAL_INPUT_FAILED'
        else:
            error_code = error.code
        calibration.atomic(RUN/'launch-failure.json', dict(reason=error_code, provider_operations=0))
        print('MANUAL_CONTINUATION_BLOCKED: ' + error_code, flush=True)
        return 1
    except Exception:
        print('MANUAL_CONTINUATION_BLOCKED: LOCAL_POLICY_OR_INPUT_FAILURE', flush=True)
        return 1
    finally:
        key = None
        supervisor.close()
        if RUN.exists():
            live_run.RUN = RUN
            live_run.save('prompt-ready.json', dict(ready=False, pid=os.getpid(), model='gemini-3.8-flash'))


if __name__ == '__main__':
    raise SystemExit(main())
