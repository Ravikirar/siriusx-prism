"""Offline, operation-backed reconciliation. Never modifies historical ledgers.

Run from this correction's configured Python path. Receipts, branch identity,
request UUIDs, row order and ledger deltas establish the operation; amount alone
is never evidence. The append-only adjustment is an accounting view, not an
invoice refund or spending authorization.
"""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from accounting import BILLING_URL, TOKEN_API_URL, RETRIEVED_DATE

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def reconcile():
    operations, proofs = [], {}

    def pin(path):
        relative = path.relative_to(OUT).as_posix()
        proofs[relative] = digest(path)
        return relative

    # Native staging records explicitly name COUNT/GENERATE; their retained
    # source/config binds those names to the Developer API :countTokens route.
    for name, source, config_name, expected in (
        ('staging-gemini-economics-rc1', 'gemini_calibration.py', 'config.json', 22),
        ('staging-gemini-dedup-rc1', 'experiment.py', 'economic_profile.json', 36)):
        folder = OUT/name
        evidence = pin(folder/'run/state.json')
        pin(folder/source); pin(folder/config_name); pin(folder/'run/ledger.json')
        records = load(folder/'run/state.json')['records']
        ledger = load(folder/'run/ledger.json')
        if len(records) != expected or ledger['new_attempts'] != expected:
            raise ValueError('RECONCILIATION_EVIDENCE_MISMATCH')
        for order, record in enumerate(records, 1):
            operation = record['operation']
            if (record['order'] != order or operation not in ('COUNT', 'GENERATE')
                    or record['http_status'] != 200 or record['error'] != 'NONE'):
                raise ValueError('RECONCILIATION_OPERATION_UNPROVEN')
            operations.append(dict(id=f'{name}:{order}',
                classification='NON_BILLABLE_TOKEN_COUNT' if operation == 'COUNT' else 'BILLABLE_GENERATION',
                source=evidence, source_record_order=order, http_status=200,
                adjustment_usd='0.001' if operation == 'COUNT' else '0'))
    pin(OUT/'staging-gemini-economics-rc1/gemini_protocol.py')
    pin(OUT/'siriusx-beta/siriusx_beta/provider.py')
    pin(OUT/'siriusx-beta/siriusx_beta/app.py')
    pin(OUT/'siriusx-beta-tranche1/tranche.py')
    beta_proof = pin(OUT/'siriusx-beta-tranche1/request-observations.json')
    with sqlite3.connect((OUT/'siriusx-beta/run/spend.sqlite3').resolve().as_uri()+'?mode=ro', uri=True) as db:
        rows = db.execute('SELECT rowid,request,amount,hour,day FROM dispatch ORDER BY rowid').fetchall()
        baseline = db.execute('SELECT amount FROM baseline').fetchone()[0]
    used = set()
    for record in load(OUT/'siriusx-beta-tranche1/request-observations.json'):
        group = [row for row in rows if row[1] == record['request_id']]
        # The retained app performs original count, optional projected count,
        # then generation. The observer records each invocation and its UUID.
        generated = int(record['generation_attempted'])
        count_calls = record['provider_operations'] - generated
        if len(group) != record['provider_operations'] or not 1 <= count_calls <= 2:
            raise ValueError('RECONCILIATION_UUID_SEQUENCE_MISMATCH')
        for i, row in enumerate(group):
            count = i < count_calls
            if count and Decimal(row[2]) != Decimal('.001'):
                raise ValueError('RECONCILIATION_RESERVATION_MISMATCH')
            used.add(row[0])
            operations.append(dict(id=f'beta-dispatch:{row[0]}', request_id=row[1],
                classification='NON_BILLABLE_TOKEN_COUNT' if count else 'BILLABLE_GENERATION',
                source=beta_proof, source_request_id=record['request_id'],
                ledger_rowid=row[0], original_reserved_usd=row[2],
                adjustment_usd='0.001' if count else '0'))
    # The 3.8 observer reserves count then generation under one UUID. Its
    # before/after ledger snapshots bound EXACTLY the following seven pairs.
    # Six full receipts and the stopped seventh generation bind the sequence;
    # reserving generation is reachable only after a successful count return.
    folder = OUT/'siriusx-beta2-gemini38-profile'
    proof = pin(folder/'run/state.json')
    budget_path = pin(folder/'run/budget.json')
    pin(folder/'calibration.py'); pin(folder/'prism_gemini38_profile.py')
    state, budget = load(folder/'run/state.json'), load(folder/'run/budget.json')
    if (state['stage'] != 'STOPPED' or state['stop_reason'] != 'PROVIDER_HTTP_ERROR'
            or len(state['records']) != 6):
        raise ValueError('RECONCILIATION_CALIBRATION_STATE_MISMATCH')
    start, stop = budget['before']['beta_dispatches'], budget['after']['beta_dispatches']
    current = [row for row in rows if start < row[0] <= stop]
    if len(current) != 14 or start != len(used):
        raise ValueError('RECONCILIATION_LEDGER_DELTA_MISMATCH')
    for index in range(7):
        count_row, generate_row = current[index*2:index*2+2]
        if (count_row[1] != generate_row[1] or Decimal(count_row[2]) != Decimal('.001')
                or Decimal(generate_row[2]) != Decimal('.00499125')):
            raise ValueError('RECONCILIATION_PAIRED_RESERVATION_MISMATCH')
        for row, count in ((count_row, True), (generate_row, False)):
            used.add(row[0])
            operations.append(dict(id=f'beta-dispatch:{row[0]}', request_id=row[1],
                classification='NON_BILLABLE_TOKEN_COUNT' if count else 'BILLABLE_GENERATION',
                source=proof, budget_source=budget_path, source_attempt_order=index+1,
                ledger_rowid=row[0], original_reserved_usd=row[2],
                adjustment_usd='0.001' if count else '0',
                evidence_basis='RECEIPT_AND_ORDER' if index < 6 else 'STOPPED_STATE_AND_SOURCE_CONTROL_FLOW'))
    if used != {row[0] for row in rows} or baseline != '0.20914973':
        raise ValueError('RECONCILIATION_UNCLASSIFIED_DISPATCH')
    raw = sum((Decimal(row[2]) for row in rows), Decimal(baseline))
    correction = sum((Decimal(row['adjustment_usd']) for row in operations), Decimal(0))
    classifications = dict(Counter(row['classification'] for row in operations))
    classifications['OTHER'] = 0
    return dict(retrieved_date=RETRIEVED_DATE, billing_url=BILLING_URL, token_api_url=TOKEN_API_URL,
        scope='ALL_RETAINED_GEMINI_STAGING_AND_BETA_OPERATIONS', operation_counts=classifications,
        operations=operations, source_sha256=proofs, before_reserved_usd=str(raw),
        proven_nonbillable_count_adjustment_usd=str(correction),
        corrected_provider_reserved_view_usd=str(raw-correction),
        conservative_cap_hold_usd=str(raw), cap_usd='1.00',
        failed_generation_hold_retained=True, historical_rows_deleted=0,
        invoice_reconciled=False, live_operations_this_task=0)


def save_reconciliation():
    result = reconcile()
    path = HERE/'BILLING_RECONCILIATION.json'
    if path.exists():
        # No resetting/recrediting ledger history when rerunning this audit.
        if load(path) != result:
            raise ValueError('RECONCILIATION_ALREADY_RECORDED_DIFFERENT_EVIDENCE')
    else:
        with path.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    return result


if __name__ == '__main__':
    result = save_reconciliation()
    print(json.dumps({k: result[k] for k in ('operation_counts', 'before_reserved_usd',
        'proven_nonbillable_count_adjustment_usd', 'corrected_provider_reserved_view_usd', 'conservative_cap_hold_usd')}))
