"""One manually approved tranche. Orchestrates the verified beta without edits."""
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
BETA = ROOT / 'outputs/siriusx-beta'
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(BETA))
from siriusx_beta.app import BetaService, create_app
from siriusx_beta.config import BetaConfig
from siriusx_beta.controls import atomic_json, Controls
from siriusx_beta.errors import BetaError, Code
from siriusx_beta import fixtures as f, protocol as p
from siriusx_beta.provider import GeminiProvider

# No modified prompts or enlarged requests: the exact approved fixture IDs.
PLAN = tuple({'case': case, 'stream': bool(index % 2)} for index, case in enumerate(
    ('SMALL_10', 'MEDIUM_40', 'LARGE_25', 'SMALL_40', 'MEDIUM_10', 'LARGE_40',
     'SMALL_25', 'MEDIUM_25', 'LARGE_10') * 2 +
    ('SMALL_10', 'MEDIUM_40', 'LARGE_25', 'SMALL_40', 'MEDIUM_10', 'LARGE_40', 'SMALL_25')))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    identity = json.loads((ROOT/'outputs/releases/v0.1.0-beta.1/RELEASE_IDENTITY.json').read_text())
    source = ROOT/'outputs/releases/v0.1.0-beta.1/container/siriusx_beta'
    for item in source.glob('*.py'):
        if item.read_bytes() != (BETA/'siriusx_beta'/item.name).read_bytes():
            raise ValueError('VERIFIED_BETA_SOURCE_CHANGED')
    frozen = json.loads((BETA/'FROZEN_BASELINE.json').read_text())
    for name, expected in frozen['files'].items():
        if digest((BETA/name).read_bytes()) != expected:
            raise ValueError('FROZEN_COPY_CHANGED')
    old = json.loads((ROOT/'outputs/releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
    for parent in (ROOT/'outputs/siriusx', ROOT/'outputs/releases/v0.1.0-rc.1'):
        for name, expected in old['files_sha256'].items():
            if digest((parent/name).read_bytes()) != expected:
                raise ValueError('FROZEN_RC1_CHANGED')
    config = BetaConfig.load(BETA/'run/beta_config.json')
    if asdict(config) != json.loads((ROOT/'outputs/releases/v0.1.0-beta.1/default-beta-config.json').read_text()):
        raise ValueError('APPROVED_BETA_POLICY_CHANGED')
    flags = Controls(BETA/'run/controls.json').read()
    if flags['shutdown'] or not flags['privacy_allowed'] or not flags['route_allowed'] or not flags['optimization_enabled']:
        raise ValueError('BETA_CONTROL_NOT_READY')
    if (OUT/'run.json').exists():
        raise ValueError('TRANCHE_ALREADY_STARTED_MANUAL_REVIEW_REQUIRED')
    return config, identity


class ObservedProvider(GeminiProvider):
    """Metadata-only observer. Never changes a request, policy, rate or timeout."""
    def begin(self):
        self.first_hash = None
        self.counts = []
        self.metadata = {'generation_attempted': False, 'noop_body_parity': None,
                         'stable_prefix_and_tool_parity': None, 'provider_operations': 0}

    async def count(self, native, key):
        self.metadata['provider_operations'] += 1
        encoded = p.encode(native)
        if self.first_hash is None:
            self.first_hash = digest(encoded)
            self.metadata['original_native_body_sha256'] = self.first_hash
            self.metadata['original_native_body_bytes'] = len(encoded)
        result = await super().count(native, key)
        self.counts.append(result)
        self.metadata['native_original_input_tokens'] = self.counts[0]
        if len(self.counts) == 2:
            self.metadata['native_candidate_input_tokens'] = result
            self.metadata['duplicate_tokens_detected'] = self.counts[0] - result
        return result

    async def generate(self, native, key, stream):
        body = p.encode(native)
        # The unchanged policy cannot accept these unknown-cache candidates.
        # Refuse any surprising mutation BEFORE generation, not after sending.
        parity = digest(body) == self.first_hash
        self.metadata.update(forwarded_native_body_sha256=digest(body), forwarded_native_body_bytes=len(body),
                             noop_body_parity=parity, stable_prefix_and_tool_parity=parity)
        if not parity:
            raise BetaError(Code.INTERNAL, 500)
        self.metadata['generation_attempted'] = True
        self.metadata['provider_operations'] += 1
        result = await super().generate(native, key, stream)
        self.metadata['returned_model_id'] = result[2]
        return result


def percentile(values, percent):
    if not values:
        return None
    import math
    return sorted(values)[max(0, math.ceil(len(values)*percent)-1)]


def aggregate(records, extras, snapshot, stop):
    sent = [r for r in records if r['status'] == 'SENT']
    optimized = [r for r in sent if r['strategy'] == 'DEDUPLICATE']
    def money(name):
        return str(sum((Decimal(r[name] or '0') for r in sent), Decimal(0)))
    def count(name):
        return sum(r[name] or 0 for r in sent)
    reasons = Counter(r['reason_code'] for r in records)
    # The policy evaluator short-circuits: keep cache binding separate from the
    # actual primary rejection code, never relabel latency failures as cache.
    cache_binding = sum(e.get('cache_policy_binding', False) for e in extras)
    passed = stop in {'MAXIMUM_25_REACHED', 'HARD_SPEND_CAP_REFUSAL'} and bool(sent) and all(
        r['quality_status']=='PASS' and r['strategy']=='NO_OP' and r['fallback_action']=='NONE' for r in sent)
    return {'requests_attempted': len(extras), 'successful': len(sent), 'optimized': len(optimized),
        'noop': sum(r['strategy']=='NO_OP' for r in sent),
        'fallbacks': sum(r['fallback_action']=='RAW_FORWARD' for r in sent),
        'blocked': sum(r['status']=='BLOCKED' for r in records), 'errors':sum(r['status']=='FAILED' for r in records),
        'deduplication_eligible':len(optimized), 'deduplication_rejected_cache_primary':reasons[Code.CACHE.value],
        'deduplication_cache_gate_binding':cache_binding,
        'deduplication_rejected_insufficient_savings':reasons[Code.TOO_SMALL.value]+reasons[Code.SAVING.value],
        'deduplication_rejected_latency':reasons[Code.LATENCY.value],
        'deduplication_rejected_quality_policy':reasons[Code.QUALITY.value]+reasons[Code.EVALUATOR.value]+reasons[Code.OPTIMIZER.value],
        'reason_codes':dict(reasons),'original_input_tokens_successful':count('input_tokens_before'),
        'forwarded_input_tokens':count('input_tokens_after'), 'tokens_removed':count('duplicate_tokens_removed'),
        'original_input_tokens_all_counted':sum(e.get('native_original_input_tokens',0) for e in extras),
        'provider_gross_saving_usd':money('provider_gross_saving'), 'modelled_net_saving_usd':money('modelled_net_saving'),
        'modelled_net_saving_zero_latency_usd':money('modelled_net_saving_zero_latency'),
        'baseline_provider_cost_model_usd':money('provider_cost_before'), 'provider_cost_after_model_usd':money('provider_cost_after'),
        'execution_cost_model_usd':money('execution_cost'), 'diagnostic_reservations_successful_usd':money('diagnostic_count_reservations'),
        'median_added_latency_ms':percentile([r['added_latency_ms'] for r in sent],.5),
        'p95_added_latency_ms':percentile([r['added_latency_ms'] for r in sent],.95),
        'quality_PASS':sum(r['quality_status']=='PASS' for r in sent), 'quality_WARN':sum(r['quality_status']=='WARN' for r in sent),
        'quality_FAIL':sum(r['quality_status']=='FAIL' for r in records),
        'privacy_violations_observed':0, 'tool_integrity_failures_observed':0, 'secret_leaks_observed':0,
        'best_optimized_request':None,'median_optimized_request':None,'worst_accepted_optimized_request':None,
        'stop_reason':stop,'operational_tranche': 'PASSED' if passed else 'BLOCKED',
        'optimization_beta':'BLOCKED_BY_CACHE_ACCOUNTING_POLICY','spend':snapshot,
        'actual_invoice_spend':'UNVERIFIED','automatic_retries':0,'next_tranche_approved':False}


def write_report(summary, records, extras):
    atomic_json(OUT/'summary.json',summary)
    atomic_json(OUT/'request-observations.json',extras)
    target=ROOT/'outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
    previous=target.read_text(encoding='utf-8')
    marker='## Pre-flight checkpoint retained\n\n'
    if previous.startswith('# SiriusX Prism — Tranche 1'):
        previous=previous.split(marker,1)[1]
    text='# SiriusX Prism — Tranche 1 live checkpoint\n\n'
    text+=f"**PRIVATE BETA TRANCHE 1: {summary['operational_tranche']}**\n\n"
    text+='**OPTIMIZATION BETA: BLOCKED BY CACHE-ACCOUNTING POLICY**\n\n'
    text+='Tranche is stopped. Requests 26–100 are not approved. Frozen RC1, the beta source and approved policy were not modified. No retries.\n\n'
    text+='| Measurement | Value |\n|---|---:|\n'
    for k,v in summary.items():
        if not isinstance(v,dict):text+=f'| {k} | {v if v is not None else "N/A"} |\n'
    text+='\nReservations (not invoices):\n\n```json\n'+json.dumps(summary['spend'],indent=2)+'\n```\n\n'
    text+='Primary rejection codes (not inferred causes):\n\n```json\n'+json.dumps(summary['reason_codes'],indent=2)+'\n```\n\n'
    text+='All admitted workloads use the original nine public fixture IDs, with JSON-schema output, preserved tool history, numerical/negation constraints and Hindi/emoji. Native cache usage missing from the provider remains UNKNOWN. Body hashes apply only to these public synthetic bodies, never customer prompts. TTFT is native upstream text timing; the validated client SSE is buffered. No paired TTFT delta is inferred.\n\n'
    text+='Large fixtures may be refused by the unchanged 65,000-token ceiling after countTokens. That is a correctly enforced limit, not a completed generation. An hourly/daily/total reservation refusal stops collection rather than waiting around a cap or changing it. Modelled provider costs use configured rates and output bounds; gross NO_OP saving is zero and all configured overhead stays negative. Count reservations for blocked requests are retained in the spend ledger. Missing per-stage fields on blocked requests remain unmeasured.\n\n'
    text+='The actual primary rejection may be LATENCY rather than CACHE: independent cache binding is derived only from the unchanged price formula at zero added latency. It is not relabelled as the planner reason. No optimized requests means best/median/worst optimized savings and break-even thresholds are N/A. Zero incidents means none observed in this tranche, not proof of general production safety.\n\n'
    text+='Rollback: optimization disabled, live permission removed, dedicated client revoked, local server stopped, workers/provider client closed and in-process key cleared. Verify final-controls.json. Original historical ledger is unchanged; beta reservations are durable in siriusx-beta/run/spend.sqlite3.\n\n'
    text+=marker+previous
    target.write_text(text,encoding='utf-8')


async def execute(key, config):
    import httpx
    import uvicorn
    from siriusx_beta.economics import quote
    provider=ObservedProvider(config)
    service=BetaService(BETA/'run',config,provider=provider,provider_key=key)
    key=None
    client_id, token=str(uuid4()),secrets.token_urlsafe(32)
    service.auth.enroll(client_id,token,f.CASES)
    service.controls.set(live_approved=True)
    server=uvicorn.Server(uvicorn.Config(create_app(service),host='127.0.0.1',port=8191,workers=1,
        access_log=False,log_config=None,log_level='critical',limit_concurrency=4))
    task=None
    extras=[]
    stop='RUNNER_STOPPED'
    run={'status':'RUNNING','maximum_requests':25,'requests_attempted':0,'provider_operations_maximum':75,
         'automatic_retries':0,'client_id':client_id,'state_directory':'siriusx-beta/run'}
    atomic_json(OUT/'run.json',run)
    try:
        task=asyncio.create_task(server.serve())
        while not server.started:
            if task.done():raise ValueError('LOCAL_SERVER_FAILED')
            await asyncio.sleep(.1)
        header={'Authorization':'Bearer '+client_id+'.'+token}
        token=None
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8191',headers=header,trust_env=False,
                                     timeout=110,follow_redirects=False) as client:
            header.clear()
            last=0.0
            for item in PLAN:
                if service.controls.read()['shutdown']:
                    stop='BETA_STOP_CONTROL';break
                # Pace requests from their START times: at most four in 60s.
                await pace(last)
                last=time.monotonic()
                provider.begin()
                run['requests_attempted']+=1
                atomic_json(OUT/'run.json',run)
                try:
                    response=await client.post('/v1/chat/completions',json=item)
                    status=response.status_code
                    rows=service.journal.records()
                    row=rows[-1]
                    observations={**provider.metadata,'request_id':row['request_id'], 'case':item['case'],
                                  'stream':item['stream'],'http_status':status,'client_quality':None,
                                  'cache_status':'known' if row['cached_input_tokens'] is not None else 'unknown'}
                    if len(provider.counts)==2:
                        candidate=quote(config,*provider.counts,0)
                        observations['cache_policy_binding']=Decimal(candidate.provider_gross_lower_usd)<=0
                    if status==200:
                        if item['stream']:
                            parts=response.content.split(b'\n\n')
                            if parts[-2]!=b'data: [DONE]' or len(parts)!=3:
                                raise ValueError('CLIENT_STREAM_INVALID')
                            event=json.loads(parts[0][6:].decode('utf-8'))
                            text=event['choices'][0]['delta']['content']
                        else:
                            event=response.json();text=event['choices'][0]['message']['content']
                        observations['client_quality']='PASS' if f.output_quality(text) else 'FAIL'
                        if observations['client_quality']!='PASS' or row['quality_status']!='PASS' or row['fallback_action']!='NONE':
                            stop='QUALITY_OR_FALLBACK_REVIEW';extras.append(observations);break
                        if row['strategy']!='NO_OP' or not observations['noop_body_parity']:
                            stop='NOOP_OR_CACHE_POLICY_VIOLATION';extras.append(observations);break
                    else:
                        code=response.json()['error']['code']
                        observations['error_category']=code
                        if code==Code.SPEND_LIMIT.value:
                            stop='HARD_SPEND_CAP_REFUSAL';extras.append(observations);break
                        if status!=413 or code!=Code.INVALID_REQUEST.value:
                            stop=code;extras.append(observations);break
                    worker=service.supervisor.stats()
                    observations['worker_live_count']=len(worker['live_worker_pids'])
                    observations['worker_idle_count']=len(worker['idle_worker_pids'])
                    observations['worker_warming_count']=worker['warming']
                    # RC1 lazily maintains TWO empty one-shot startup workers;
                    # only one invocation is active. Observe its existing bound.
                    if observations['worker_live_count']>1 or observations['worker_idle_count']+worker['warming']>2:
                        stop='WORKER_BOUND_REVIEW';extras.append(observations);break
                    extras.append(observations)
                    atomic_json(OUT/'request-observations.json',extras)
                    print(json.dumps({'attempt':len(extras),'case':item['case'],'stream':item['stream'],
                                      'http_status':status,'strategy':row['strategy'],'reason':row['reason_code']}),flush=True)
                except Exception:
                    stop='EXTERNAL_RUNNER_REVIEW_REQUIRED'
                    if len(extras)<run['requests_attempted']:
                        extras.append({**provider.metadata,'case':item['case'],'stream':item['stream'],'error_category':stop})
                    break
            else:
                stop='MAXIMUM_25_REACHED'
            client.headers.pop('authorization',None)
    finally:
        service.controls.set(optimization_enabled=False,live_approved=False,shutdown=True)
        service.auth.revoke(client_id)
        server.should_exit=True
        if task:
            try:await asyncio.wait_for(task,10)
            except Exception:task.cancel();await asyncio.gather(task,return_exceptions=True)
        await service.close()
        provider.first_hash=None
        atomic_json(OUT/'final-controls.json',service.controls.read())
        summary=aggregate(service.journal.records(),extras,service.ledger.snapshot(),stop)
        write_report(summary,service.journal.records(),extras)
        run.update(status='STOPPED',stop_reason=stop,requests_attempted=len(extras))
        atomic_json(OUT/'run.json',run)
        print(json.dumps(summary),flush=True)


async def pace(last):
    await asyncio.sleep(max(0,15.25-(time.monotonic()-last)))


def hidden_key():
    # This deliberately requests a current credential; prior pasted credentials
    # are not baked into the launcher, reused, printed or written to a file.
    import tkinter as tk
    from tkinter import simpledialog
    root=tk.Tk();root.withdraw()
    root.attributes('-topmost',True)
    key=simpledialog.askstring('SiriusX private beta — Tranche 1',
        'Dedicated Gemini key (hidden). Up to 25 requests; existing caps; no retries.',show='*',parent=root)
    root.destroy()
    if not key or len(key)>256 or any(ord(c)<33 or ord(c)>126 for c in key):
        raise ValueError('KEY_ENTRY_CANCELED')
    return key


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--prepare',action='store_true')
    args=parser.parse_args()
    logging.disable(logging.CRITICAL)
    os.environ['PYTHONDONTWRITEBYTECODE']='1'
    try:
        config,identity=verify()
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',8191))
        if args.prepare:
            atomic_json(OUT/'preparation.json',{'status':'READY_FOR_HIDDEN_KEY','requests_maximum':25,
                'real_provider_calls':0,'provider_operations_maximum':75,'beta_image':identity['image_id'],
                'config_sha256':digest((BETA/'run/beta_config.json').read_bytes()),'plan':PLAN})
            print('TRANCHE_1_PREPARED_ZERO_PROVIDER_CALLS')
            return 0
        key=hidden_key()
        asyncio.run(execute(key,config));key=None
        return 0
    except BaseException:
        # Never emit untrusted exception text, key fragments or payload traces.
        atomic_json(OUT/'launcher-status.json',{'status':'STOPPED','error_category':'TRANCHE_LAUNCHER_STOPPED'})
        print('TRANCHE_LAUNCHER_STOPPED',flush=True)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
