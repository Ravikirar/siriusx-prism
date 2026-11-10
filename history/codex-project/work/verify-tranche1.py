"""Independent post-run metadata-only reconciliation. No provider calls."""
from pathlib import Path
from dataclasses import asdict
from decimal import Decimal
from collections import Counter,defaultdict
import hashlib
import json
import re
import sqlite3
import sys
import datetime

ROOT=Path(__file__).resolve().parent.parent
BETA=ROOT/'outputs/siriusx-beta'
OUT=ROOT/'outputs/siriusx-beta-tranche1'
sys.path.insert(0,str(BETA))
from siriusx_beta.config import BetaConfig
from siriusx_beta.controls import ParentLedgerGuard,atomic_json
from siriusx_beta.economics import quote
from siriusx_beta.telemetry import validate

config=BetaConfig.load(BETA/'run/beta_config.json')
run=json.loads((OUT/'run.json').read_text())
summary=json.loads((OUT/'summary.json').read_text())
observations=json.loads((OUT/'request-observations.json').read_text())
records=[validate(json.loads(line)) for line in (BETA/'run/metadata.jsonl').read_text().splitlines()]
checks={}
def check(name,value):
    checks[name]=bool(value)
    if not value:raise ValueError('TRANCHE_VERIFICATION_FAILED:'+name)
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

check('stopped_at_20_not_25',run['status']=='STOPPED' and len(records)==len(observations)==run['requests_attempted']==20)
check('approval_bound',len(records)<=25)
check('unique_requests_no_retry',len({r['request_id'] for r in records})==20 and run['automatic_retries']==0)
check('observation_record_binding',{r['request_id'] for r in records}=={v['request_id'] for v in observations})
sent=[r for r in records if r['status']=='SENT']
obs={v['request_id']:v for v in observations}
check('successful_noop_13',len(sent)==13 and all(r['strategy']=='NO_OP' for r in sent))
check('13_quality_pass',all(r['quality_status']=='PASS' and obs[r['request_id']]['client_quality']=='PASS' for r in sent))
check('no_fallback_or_error',all(r['fallback_action']=='NONE' and r['error_category']=='NONE' for r in sent))
check('no_silent_optimization',all(r['input_tokens_before']==r['input_tokens_after'] and r['duplicate_tokens_removed']==0 for r in sent))
check('13_byte_parity',all(obs[r['request_id']]['original_native_body_sha256']==obs[r['request_id']]['forwarded_native_body_sha256'] and obs[r['request_id']]['noop_body_parity'] and obs[r['request_id']]['stable_prefix_and_tool_parity'] for r in sent))
check('native_input_accounting_parity',all(r['input_tokens_before']==obs[r['request_id']]['native_original_input_tokens'] for r in sent))
check('cache_unknown_preserved',all(r['cached_input_tokens'] is None and obs[r['request_id']]['cache_status']=='unknown' for r in records))
check('both_stream_modes',{obs[r['request_id']]['stream'] for r in sent}=={True,False})
check('all_original_nine_templates_attempted',len({v['case'] for v in observations})==9)
check('provider_profile_fixed',all(v.get('returned_model_id')==config.model for v in observations if v['generation_attempted']))
check('observed_pool_bounded',all(v.get('worker_live_count',0)<=1 and v.get('worker_idle_count',0)+v.get('worker_warming_count',0)<=2 for v in observations))
blocked=[r for r in records if r['status']=='BLOCKED']
check('seven_blocked_no_failed',len(blocked)==7 and not any(r['status']=='FAILED' for r in records))
check('six_safe_size_refusals',sum(r['reason_code']=='BETA_INVALID_REQUEST' for r in blocked)==6 and all(not obs[r['request_id']]['generation_attempted'] and obs[r['request_id']]['native_original_input_tokens']>65000 for r in blocked if r['reason_code']=='BETA_INVALID_REQUEST'))
check('cap_refused_before_generation',records[-1]['reason_code']=='BETA_SPEND_LIMIT_REACHED' and not observations[-1]['generation_attempted'] and run['stop_reason']=='HARD_SPEND_CAP_REFUSAL')
check('no_optimization_gross_credit',sum(Decimal(r['provider_gross_saving']) for r in sent)==0)
check('latency_gate_honored',all(r['reason_code']=='LATENCY_BUDGET_EXCEEDED' and r['added_latency_ms']>500 for r in sent))
for r in sent:
    result=quote(config,r['input_tokens_before'],r['input_tokens_after'],r['added_latency_ms'])
    expected=-Decimal(result.execution_usd)-Decimal(r['diagnostic_count_reservations'])-Decimal(result.latency_penalty_usd)
    check('net_reconciled:'+r['request_id'],expected==Decimal(r['modelled_net_saving'])<0)
cache_checks=[v for v in observations if 'native_candidate_input_tokens' in v]
check('14_cache_negative_candidates',len(cache_checks)==14 and all(Decimal(quote(config,v['native_original_input_tokens'],v['native_candidate_input_tokens'],0).provider_gross_lower_usd)<0 for v in cache_checks))

uri=(BETA/'run/spend.sqlite3').resolve().as_uri()+'?mode=ro'
with sqlite3.connect(uri,uri=True) as db:
    dispatch=list(db.execute('SELECT request,amount,hour,day FROM dispatch'))
    admissions=list(db.execute('SELECT request,day FROM admission'))
    inherited=db.execute('SELECT amount FROM baseline').fetchall()
check('historical_spend_retained',inherited==[('0.20914973',)])
check('20_durable_admissions',len(admissions)==20 and {r[0] for r in admissions}==set(obs))
check('47_dispatches_and_no_extra_provider_calls',len(dispatch)==sum(v['provider_operations'] for v in observations)==47)
amount=sum((Decimal(x[1]) for x in dispatch),Decimal(0))
check('all_reservations_retained',amount==Decimal(summary['spend']['beta_reserved_usd'])==Decimal('0.09653950'))
check('total_below_one_dollar',amount+Decimal(inherited[0][0])==Decimal('0.30568923')<=Decimal(1))
perrequest=defaultdict(Decimal);perhour=defaultdict(Decimal);perday=defaultdict(Decimal)
for rid,value,hour,day in dispatch:
    perrequest[rid]+=Decimal(value);perhour[hour]+=Decimal(value);perday[day]+=Decimal(value)
check('per_request_cap_respected',all(x<=config.money('maximum_request_cost_usd') for x in perrequest.values()))
check('hourly_cap_respected',all(x<=config.money('maximum_hourly_provider_spend_usd') for x in perhour.values()))
check('daily_cap_respected',all(x<=config.money('maximum_daily_provider_spend_usd') for x in perday.values()))
last=observations[-1]
refused=(Decimal(last['native_original_input_tokens'])*config.money('input_usd_per_million')+config.maximum_output_tokens*config.money('output_usd_per_million'))/1000000
check('next_generation_would_exceed_hourly_cap',len(perhour)==1 and amount+refused>config.money('maximum_hourly_provider_spend_usd'))
check('last_request_only_count_reservations',perrequest[last['request_id']]==Decimal('0.002'))
ParentLedgerGuard().check();check('historical_parent_pin_intact',True)
flags=json.loads((BETA/'run/controls.json').read_text())
check('rollback_and_shutdown_effective',not flags['optimization_enabled'] and not flags['live_approved'] and flags['shutdown'])
auth=json.loads((BETA/'run/auth-verifiers.json').read_text())
check('tranche_token_revoked',auth[run['client_id']]['revoked'])
check('auth_hashes_only',all(set(x)=={'salt','verifier','revoked','cases'} for x in auth.values()))
runtime_files=[BETA/'run/metadata.jsonl',BETA/'run/auth-verifiers.json',OUT/'request-observations.json',OUT/'summary.json',OUT/'run.json']
check('runtime_metadata_no_secret_marker',all(not re.search(r'Bearer |x-goog-api-key|Authorization|AIza[A-Za-z0-9_-]{20,}|AQ\.[A-Za-z0-9_-]{20,}|sk_[a-zA-Z0-9]{20,}',path.read_text()) for path in runtime_files))
check('closed_observation_keys',all(not {'prompt','messages','content','output','api_key','authorization','response_body','embedding'}.intersection(v) for v in observations))

identity=json.loads((ROOT/'outputs/releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
for parent_label,parent in [('frozen_source',ROOT/'outputs/siriusx'),('frozen_release',ROOT/'outputs/releases/v0.1.0-rc.1')]:
    for name,expected in identity['files_sha256'].items():check(parent_label+':'+name,digest(parent/name)==expected)
for name,expected in json.loads((BETA/'FROZEN_BASELINE.json').read_text())['files'].items():check('copied_baseline:'+name,digest(BETA/name)==expected)
for path in (ROOT/'outputs/releases/v0.1.0-beta.1/container/siriusx_beta').glob('*.py'):
    check('beta_source_unchanged:'+path.name,path.read_bytes()==(BETA/'siriusx_beta'/path.name).read_bytes())
check('approved_configuration_unchanged',asdict(config)==json.loads((ROOT/'outputs/releases/v0.1.0-beta.1/default-beta-config.json').read_text()))

cohorts={}
for r in sent:
    size='small' if r['input_tokens_before']<8192 else 'medium' if r['input_tokens_before']<32768 else 'large'
    ratio=Decimal(r['duplicate_ratio'])
    density='<5%' if ratio<Decimal('.05') else '5–15%' if ratio<Decimal('.15') else '15–30%' if ratio<=Decimal('.30') else '>30%'
    name=size+' / '+density
    item=cohorts.setdefault(name,{'requests':0,'original_input_tokens':0,'removed_tokens':0,'gross_saving_usd':'0','modelled_net_saving_usd':'0'})
    item['requests']+=1;item['original_input_tokens']+=r['input_tokens_before']
    item['modelled_net_saving_usd']=str(Decimal(item['modelled_net_saving_usd'])+Decimal(r['modelled_net_saving']))
summary.update(independent_verification_passed=sum(checks.values()),independent_verification_failed=0,
    streaming_successful=sum(obs[r['request_id']]['stream'] for r in sent),
    nonstreaming_successful=sum(not obs[r['request_id']]['stream'] for r in sent),
    cohorts=cohorts,blocked_request_count_reservations_usd='0.008',
    diagnostic_reservations_all_usd='0.034',refused_generation_reservation_usd=str(refused),
    cumulative_provider_attempts_including_history=145+47,
    modelled_net_saving_scope='13 completed requests; additional 0.008 count reservations retained for 7 blocked requests; blocked execution/latency unmeasured',
    added_latency_within_optimization_limit=False,
    overall_controlled_private_beta='BLOCKED', no_further_live_calls=True)
atomic_json(OUT/'summary.json',summary)
atomic_json(OUT/'verification.json',{'checks':checks,'checks_passed':sum(checks.values()),'checks_failed':0,'new_provider_calls':0,'timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
atomic_json(OUT/'launcher-status.json',{'status':'STOPPED','stop_reason':'HARD_SPEND_CAP_REFUSAL','provider_operations_completed':47,'requests_attempted':20})

target=ROOT/'outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
text=target.read_text(encoding='utf-8')
text=text.replace('**PRIVATE BETA TRANCHE 1: PASSED**','SIRIUSX PRISM 0.1.0-beta.1\n\n**PRIVATE BETA TRANCHE 1: PASSED**\n\n**OPERATIONAL BETA: PASSED**',1)
insert='''## Independent post-run reconciliation

The hourly cap refused the 20th request's $0.00754925 generation reservation: $0.09653950 + $0.00754925 would exceed $0.10. Only its two $0.001 count reservations were committed. Six other large requests exceeded 65,000 tokens and were refused before generation. Collection stopped without retries or waiting around the limit. The 47 new provider operations reconcile as 34 countTokens calls and 13 generations; lifetime operations including staging are 192.

Thirteen completed requests forwarded 210,222 unchanged native input tokens; all native input accounting, byte-body/stable-prefix/tool parity and both server/client output-quality checks passed. Streaming and non-streaming completion counts are shown below. No deduplication was dispatched. All 13 primary rejection codes were LATENCY_BUDGET_EXCEEDED. Fourteen counted candidates independently fail the unchanged cache-conservative economics even at zero latency; that includes the budget-blocked last request. These are separate constraints, not 14 completed optimizations.

**Performance blocker:** median preparation overhead was 1,684.11 ms and nearest-rank P95 was 2,382.99 ms, both above the 500 ms eligibility ceiling. This did not bypass the guard: all requests remained NO_OP. The limited operational tranche pass does not meet the overall 100-eligible-request/private-beta economic or latency gate. That overall gate remains BLOCKED.

**Accounting scope:** completed-request gross saving is $0; net under the configured $0.001/s latency valuation is -$0.048420993, and zero-latency net is -$0.0266519. These aggregates cover 13 completed requests. The seven blocked requests retain another $0.008 in count reservations. Adding only that measured reservation cost yields -$0.056420993; this still excludes their unmeasured execution/latency, so it is not complete tranche TCO or invoice spend. Actual billing and cache discounts remain unverified. Native TTFT is available only for streaming; no paired TTFT delta is claimed.

Existing metadata does not contain blocked-stage timing or execution-cost estimates, so those values remain unmeasured rather than invented. The live provider outputs/keys were never recorded. Schema validation, fixed metadata fields, hash-only authentication, source integrity and independent reservation checks passed. This is evidence for the tested workload, not a claim of production readiness.

'''
insert+=f"Independent checks: **{sum(checks.values())} passed, 0 failed**. Completed streams: **{summary['streaming_successful']}**; non-stream completions: **{summary['nonstreaming_successful']}**. Run client revoked; live permission and optimization disabled; shutdown is active.\n\n"
insert+='Completed-request cohort results:\n\n| Size / duplicate density | Requests | Original tokens | Gross saving | Modelled net saving |\n|---|---:|---:|---:|---:|\n'
for name,v in cohorts.items():insert+=f"| {name} | {v['requests']} | {v['original_input_tokens']} | $0 | ${Decimal(v['modelled_net_saving_usd']):.8f} |\n"
insert+='\nAll attempted large fixtures were outside the unchanged token ceiling, so there are no completed large-cohort results. Best/median/worst optimized requests and empirical break-even boundaries remain N/A. Requests beyond this stopped tranche require separate approval.\n\n'
text=text.replace('## Pre-flight checkpoint retained\n\n',insert+'## Pre-flight checkpoint retained\n\n',1)
target.write_text(text,encoding='utf-8')

latest=f'''# Tranche 1 checkpoint — STOPPED

SiriusX Prism 0.1.0-beta.1 operational tranche PASSED in its observed scope: 20 attempts, 13 NO_OP completions, 6 safe token-cap refusals and 1 hourly-cap refusal; 47 provider operations; $0.09653950 new reservations and $0.30568923 lifetime reservations. No retries. Cache and latency economics block optimization: zero optimized; median overhead 1.684 s / P95 2.383 s exceeds 500 ms. Gross saving $0; modelled net -$0.048420993 on 13 completed requests, plus $0.008 blocked count reservations. Never call the full optimization beta PASSED or production-ready. Requests 26–100 are not approved. Live flags OFF, shutdown ON, run client revoked, runner stopped. RC1 and beta source/config unchanged. Main report `outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md`; metadata/evidence `outputs/siriusx-beta-tranche1/`. Independent reconciliation {sum(checks.values())} checks passed. No new provider calls during verification.

## Earlier checkpoints (retained)

'''
for path in (ROOT/'CLAUDE.md',ROOT/'outputs/claude-handoff/HANDOFF.md'):
    previous=path.read_text(encoding='utf-8')
    if previous.startswith('# Tranche 1 checkpoint'):previous=previous.split('## Earlier checkpoints (retained)\n\n',1)[1]
    path.write_text(latest+previous,encoding='utf-8')
print(json.dumps({'checks_passed':sum(checks.values()),'checks_failed':0,'provider_calls_new':0,'tranche_stopped':True,'streaming_completions':summary['streaming_successful'],'summary_updated':True}))
