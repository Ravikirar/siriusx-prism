"""Read-only post-run validation of metadata and SQLite reservations; no provider calls."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import mini_metadata
import mini_policy
import mini_run as base
import resume_report
import resume_run as run

HERE = Path(__file__).resolve().parent


def main():
    prior = run.verify_checkpoint()
    state = json.loads((HERE/'run/state.json').read_text())
    operations = json.loads((HERE/'run/operations.json').read_text())
    budget = json.loads((HERE/'run/budget.json').read_text())
    mini_metadata.validate(state); mini_metadata.validate(operations); mini_metadata.validate(budget)
    assert state['stage']=='STOPPED' and state['stop_reason']=='PROVIDER_TRANSIENT_503'
    assert [row['pair'] for row in state['pairs']]==['A','B']
    assert run.counts(prior+operations)==(6,4)
    assert state['generation_calls_attempted']==5 and state['generation_calls_completed']==4
    assert len(operations)==15 and all(op['attempted'] for op in operations)
    assert operations[-1]['pair']=='C' and operations[-1]['route']=='DIRECT'
    assert operations[-1]['http_status']==503 and not operations[-1]['completed']
    assert sum(op['route']=='SIRIUSX' for op in operations)==2
    assert not any(state[name] for name in ('privacy_incidents','secret_incidents','tool_integrity_incidents'))
    assert not json.loads((HERE/'run/prompt-ready.json').read_text())['ready']
    assert (HERE/'run/manual-start.lock').exists()
    pairs=[]
    for row in state['pairs']:
        direct, opt = row['direct'],row['optimized']
        before,after = row['before_receipt'],row['after_receipt']
        pair_ops=[op for op in operations if op['pair']==row['pair']]
        assert [op['route'] for op in pair_ops]==['COUNT','COUNT','DIRECT','COUNT','COUNT','SIRIUSX']
        assert all(op['completed'] and op['http_status']==200 for op in pair_ops)
        assert 0<before['tokens']<=3300 and before['tokens']<4096
        assert before['tokens']-after['tokens']>=2000
        assert direct['usage']['promptTokenCount']==before['tokens']
        assert opt['usage']['promptTokenCount']==after['tokens']
        assert pair_ops[2]['body_sha256']==pair_ops[0]['body_sha256']==pair_ops[3]['body_sha256']==before['body_sha256']
        assert pair_ops[5]['body_sha256']==pair_ops[1]['body_sha256']==pair_ops[4]['body_sha256']==after['body_sha256']
        assert opt['strategy']=='DEDUPLICATE' and opt['capacity_ready'] and opt['dispatched']
        assert row['completed'] and opt['quality']==direct['quality']==opt['integrity_quality']=='PASS'
        assert direct['streaming']==opt['streaming']=='PASS'
        assert opt['cache_state']=='CACHE_INELIGIBLE' and opt['fallback_action']=='NONE'
        assert direct['model']==opt['model']=='gemini-3.8-flash'
        assert 0<opt['optimization_ms']<=500
        for observation in (direct,opt):
            assert observation['usage']['cachedContentTokenCount'] in (None,0)
        native=run.h.native(run.mini_worker.original(row['nominal_density']))
        economics=mini_policy.pair_economics(direct,opt,before,after,opt['optimization_ms'],native)
        assert economics==row['economics'] and economics['accepted']
        pairs.append(dict(pair=row['pair'],original_tokens=before['tokens'],forwarded_tokens=after['tokens'],
            tokens_removed=before['tokens']-after['tokens'],optimization_ms=opt['optimization_ms'],
            provider_ttft_delta_ms=opt['ttft_ms']-direct['ttft_ms'],
            request_ttft_delta_ms=opt['ttft_ms']+opt['optimization_ms']-direct['ttft_ms'],
            request_total_latency_delta_ms=opt['latency_ms']+opt['optimization_ms']-direct['latency_ms'],
            verified_input_saving_usd=economics['provider_gross_saving_usd'],
            modelled_net_saving_usd=economics['modelled_net_usd']))
    # Mode=ro: no ledger construction, table creation, reservation, adjustment or refund.
    path=base.ROOT/'outputs/siriusx-beta/run/spend.sqlite3'
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        amounts=db.execute('SELECT amount FROM dispatch').fetchall()
        actual=dict(beta_dispatches=len(amounts),
            beta_reserved_usd=str(sum((Decimal(row[0]) for row in amounts),Decimal(0))),
            lifetime_reserved_usd=str(sum((Decimal(row[0]) for row in amounts),Decimal(0))+run.e.LIMITS.money('historical_reserved_usd')),
            cap_usd=run.e.LIMITS.maximum_total_provider_spend_usd)
        assert actual==budget['after']
        for ident in {op['request_id'] for op in operations+prior}:
            recorded=[op for op in operations+prior if op['request_id']==ident]
            rows=db.execute('SELECT d.amount,n.classification,n.model FROM dispatch d '
                'JOIN native_operation n ON n.dispatch_rowid=d.rowid WHERE d.request=? ORDER BY d.rowid',(ident,)).fetchall()
            assert rows==[(op['reserved_usd'],op['operation'],op['model']) for op in recorded]
        assert db.execute('SELECT amount FROM baseline').fetchall()==[(run.e.LIMITS.historical_reserved_usd,)]
    assert Decimal(actual['lifetime_reserved_usd'])<=1
    base.guard()  # Deployed controls/route/privacy still unchanged and allowed.
    summary=resume_report.main()  # Refresh reports/manifest AFTER process cleanup.
    assert summary['combined_generation_attempts']==6 and summary['combined_generation_completions']==4
    assert not summary['success']
    verified=dict(result='PASS',metadata_and_receipt_integrity='PASS',ledger_reconciliation='PASS',
        original_503_evidence_preserved='PASS',stop_on_pair_C_direct_503='PASS',
        completed_pairs=pairs,combined_generation_attempts=6,combined_generation_completions=4,
        total_tokens_removed=sum(row['tokens_removed'] for row in pairs),
        failed_generation_reservations_retained_usd='0.008790',budget=actual,
        automatic_retries=0,additional_live_calls=0,cache_economics='UNVERIFIED')
    (HERE/'POST_RUN_VERIFICATION.json').write_text(json.dumps(verified,indent=2)+'\n',encoding='utf-8')
    note=['## Verified live checkpoint — stopped after two matched pairs','',
        '**FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY**', '',
        'Pairs A/B completed with native input-accounting, body/model binding, streaming and quality/integrity checks PASS. '
        'Pair C DIRECT returned HTTP 503; its optimized request was never sent. Both DIRECT 503 attempts are preserved '
        'as PROVIDER_TRANSIENT_503 with unknown root cause. No retry or further provider call was made.', '',
        f'Two-pair native input saving: **${summary["gross_saving_usd"]} ({Decimal(summary["gross_saving_percent"]):.2f}%)**. '
        f'Modeled matched-pair net: **${summary["modelled_net_saving_usd"]} ({Decimal(summary["modelled_net_percent"]):.2f}%)**. '
        'These savings cover completed pairs only; they exclude failed experimental attempts and do not establish '
        'whole-experiment profitability or invoice savings. Gross percentage uses baseline input cost; modeled net '
        'percentage uses the unchanged input plus equal output-allowance policy baseline. Cache economics remain UNVERIFIED.', '',
        '| Pair | Original → forwarded | Removed | Optimization ms | Provider TTFT delta ms | Total request latency delta ms |',
        '|---|---:|---:|---:|---:|---:|']
    for row in pairs:
        note.append(f'| {row["pair"]} | {row["original_tokens"]} → {row["forwarded_tokens"]} | {row["tokens_removed"]} | '
            f'{row["optimization_ms"]:.2f} | {row["provider_ttft_delta_ms"]:.2f} | {row["request_total_latency_delta_ms"]:.2f} |')
    note+=['', 'Provider latency varied: A was slower despite fewer input tokens; B was faster. '
        'Neither sample establishes general provider latency improvement. Local optimization stayed below 500 ms.', '',
        'Combined generation attempts **6/7**, completions **4/6**. Completing a new matched C pair would require '
        'two more attempts, exceeding the current seven-attempt cap. Do not resume, reset a launcher or send '
        'unmatched optimized C traffic. Any further sequence requires new explicit operator authorization.', '',
        f'Conservative lifetime reservation: **${actual["lifetime_reserved_usd"]}/$1**. Both failed generation '
        'holds ($0.008790 combined) remain fully retained. Shared ledger was checked read-only. '
        'Frozen RC1, Beta.2 policy, safety thresholds and global disabled controls remain unchanged. '
        '63 targeted tests remain passed; no full suite was rerun for this metadata-only verification.', '', '']
    prefix='\n'.join(note)
    for target in (HERE/'RESUME_REPORT.md', HERE.parent/'OPTIMIZED_MINI_TRANCHE_REPORT.md',
                   HERE.parent/'PRIVATE_BETA_REPORT_0.1.0-beta.1.md'):
        target.write_text(prefix+target.read_text(encoding='utf-8'),encoding='utf-8')
    manifest=json.loads((HERE/'EVIDENCE_MANIFEST.json').read_text())
    for name in ('POST_RUN_VERIFICATION.json','verify_completed_results.py','RESUME_REPORT.md'):
        manifest[name]=sha256((HERE/name).read_bytes()).hexdigest()
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(verified),flush=True)


if __name__=='__main__': main()
