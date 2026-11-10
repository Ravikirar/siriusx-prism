"""300 offline ASGI NO_OP measurements; no sockets, keys or provider client."""
import argparse
import asyncio
from contextvars import ContextVar
from dataclasses import replace
import json
import logging
import math
import os
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
BETA=ROOT/'outputs/siriusx-beta'
sys.path.insert(0,str(BETA))
from meter import Meter
from siriusx_beta.app import BetaService,create_app
import siriusx_beta.app as APP_MODULE
from siriusx_beta.config import BetaConfig
from siriusx_beta.fixtures import CASES,EXPECTED
from siriusx_optimizer.plugins.models import PluginSpec

TRACE=ContextVar('offline_trace',default=None)


class Trace:
    def __init__(self):
        self.meter=Meter();self.boundaries={};self.child={};self.provider_cpu_ms=0
    def point(self,name):self.boundaries[name]=perf_counter()


class MockProvider:
    """No httpx or transport, no sockets; counts are explicitly TEST DATA."""
    def __init__(self,before):self.before=before;self.counter_calls=0
    async def close(self):pass
    async def count(self,native,key):
        trace=TRACE.get();start=perf_counter()
        if self.counter_calls==0:trace.point('count_original_start')
        else:trace.point('count_candidate_start')
        self.counter_calls+=1
        result=self.before if self.counter_calls==1 else int(self.before*.6)
        trace.provider_cpu_ms+=(perf_counter()-start)*1000
        return result
    async def generate(self,native,key,stream):
        trace=TRACE.get();trace.point('generation_start');start=perf_counter()
        text=json.dumps(EXPECTED,ensure_ascii=False)
        counts={'promptTokenCount':self.before,'cachedContentTokenCount':None,'candidatesTokenCount':49,
                'thoughtsTokenCount':None,'totalTokenCount':self.before+49}
        duration=(perf_counter()-start)*1000
        trace.provider_cpu_ms+=duration;trace.point('generation_end')
        return text,counts,BetaConfig().model,0.0 if stream else None,duration


class ASGIObserver:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        trace=TRACE.get();trace.point('arrival')
        async def watched(message):
            if message['type']=='http.response.start':trace.point('response_headers')
            if message['type']=='http.response.body':
                if 'client_first_body' not in trace.boundaries:trace.point('client_first_body')
                if not message.get('more_body',False):trace.point('response_body_end')
            await send(message)
        return await self.app(scope,receive,watched)


def percentile(values,p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else None


def statistics(values):
    return {'samples':len(values),'median_ms':percentile(values,.5),'p90_ms':percentile(values,.9),
            'p95_ms':percentile(values,.95),'p99_ms':percentile(values,.99)}


async def bench(size,samples,state):
    import httpx
    module=APP_MODULE
    config=BetaConfig()
    # Large shape is the unchanged 800-unit fixture. Native counts below its
    # actual count are MOCK DATA for CPU shape profiling, NOT admission proof.
    before={'SMALL':7000,'MEDIUM':27000,'LARGE':64000}[size]
    provider=MockProvider(before)
    service=BetaService(state/config.model/size,config,provider=provider,provider_key='TEST_DATA_ONLY_NO_NETWORK')
    client_id,token=str(uuid4()),'TEST_DATA_'+'x'*43
    service.auth.enroll(client_id,token,CASES)
    service.controls.set(live_approved=True)
    items=[(service,'authorize','auth'),(service.auth,'authorize_client','auth_dispatch_recheck'),
           (service.controls,'check','privacy_route'),(service.parent_ledger,'check','historical_ledger_check'),
           (service.ledger,'admit','spend_admission'),(service.ledger,'reserve','spend_reservation'),
           (service.journal,'write','telemetry'),(module.f,'fixture','fixture_construction'),
           (module.f,'render','serialization'),(module.f,'native','serialization'),
           (module.f,'distinct','duplicate_scan'),(module.f,'output_quality','post_quality'),
           (module,'quote','economic_estimator')]
    if module.__name__=='siriusx_beta2.app':
        items.extend([(module,'analyze_request','analysis_parent'),(module,'plan_request','planner_parent')])
    originals=[]
    for obj,name,tag in items:
        old=getattr(obj,name);originals.append((obj,name,old))
        def wrap(operation,label):
            def call(*args,**kwargs):
                trace=TRACE.get()
                with trace.meter.span(label):return operation(*args,**kwargs)
            return call
        setattr(obj,name,wrap(old,tag))
    supervisor_call=service.supervisor.call
    def supervised(spec,value,**kwargs):
        trace=TRACE.get()
        with trace.meter.span('worker_wall_including_startup_ipc'):
            outcome=supervisor_call(PluginSpec(module='bench_worker',function='transform'),value,**kwargs)
        if outcome.success and type(outcome.value) is dict:
            clean=dict(outcome.value);trace.child=clean.pop('offline_benchmark',{})
            outcome=replace(outcome,value=clean)
        return outcome
    service.supervisor.call=supervised
    run_original=service.run
    async def watched_run(*args,**kwargs):
        TRACE.get().point('run_start')
        try:return await run_original(*args,**kwargs)
        finally:TRACE.get().point('run_end')
    service.run=watched_run
    rows=[]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=ASGIObserver(create_app(service))),
                base_url='http://offline.test',headers={'authorization':'Bearer '+client_id+'.'+token},trust_env=False) as client:
            for index in range(samples):
                # Untimed independent mocked-spend epochs. All real SQLite
                # durability/guards run, but 300 mocked calls never spend money.
                with service.ledger._connect() as db:
                    db.execute('DELETE FROM dispatch');db.execute('DELETE FROM admission')
                service.admission.rates.clear()
                service.controls.set(shutdown=False,optimization_enabled=True,live_approved=True)
                provider.counter_calls=0
                trace=Trace();current=TRACE.set(trace)
                start=perf_counter()
                response=await client.post('/v1/chat/completions',json={'case':size+'_40','stream':bool(index%2)})
                end=perf_counter();TRACE.reset(current)
                row=service.journal.records()[-1]
                bounds=trace.boundaries
                local=(bounds['response_body_end']-bounds['arrival'])*1000-trace.provider_cpu_ms
                pre=(bounds.get('generation_start',bounds['run_start'])-bounds['arrival'])*1000
                post=(bounds['response_body_end']-bounds.get('generation_end',bounds['run_end']))*1000
                meter=trace.meter.metadata();child=trace.child.get('exclusive_ms',{})
                stages=dict(meter['exclusive_ms'])
                for name,duration in child.items():stages['worker_'+name]=duration
                worker_cpu=sum(child.values())
                worker_wall=meter['inclusive_ms'].get('worker_wall_including_startup_ipc',0)
                rows.append({'size':size,'sample':index+1,'stream':bool(index%2),'status':response.status_code,
                    'strategy':row['strategy'],'quality':row['quality_status'],'fallback':row['fallback_action'],
                    'mock_before_tokens':before,'local_total_ms':local,'asgi_client_completion_ms':(end-start)*1000,
                    'siriusx_pre_provider_ms':pre,'siriusx_post_provider_ms':post,
                    'local_ttft_ms':(bounds.get('client_first_body',bounds['response_body_end'])-bounds['arrival'])*1000-trace.provider_cpu_ms,
                    'provider_mock_cpu_ms':trace.provider_cpu_ms,'provider_network_ms':0,
                    'auth_ms':meter['inclusive_ms'].get('auth',0),
                    'analysis_ms':child.get('analysis',0)+child.get('structure',0)+child.get('tokenization',0)+meter['inclusive_ms'].get('analysis_parent',0),
                    'planner_ms':child.get('planner',0)+meter['inclusive_ms'].get('planner_parent',0),'telemetry_ms':meter['inclusive_ms'].get('telemetry',0),
                    'worker_wall_ms':worker_wall,'worker_internal_ms':worker_cpu,
                    'worker_startup_ipc_scheduler_residual_ms':max(0,worker_wall-worker_cpu),
                    'stages_exclusive_ms':stages,'parent_calls':meter['calls'],'worker_calls':trace.child.get('calls',{})})
                if (index+1)%25==0:print(json.dumps({'size':size,'samples_done':index+1,'local_latest_ms':local}),flush=True)
    finally:
        for obj,name,old in reversed(originals):setattr(obj,name,old)
        service.supervisor.call=supervisor_call
        await service.close()
    return rows


async def run(samples,state):
    all_rows=[]
    for size in ('SMALL','MEDIUM','LARGE'):
        all_rows.extend(await bench(size,samples,state))
    fields=('local_total_ms','asgi_client_completion_ms','siriusx_pre_provider_ms','siriusx_post_provider_ms','local_ttft_ms',
            'auth_ms','analysis_ms','planner_ms','telemetry_ms','worker_wall_ms','worker_internal_ms',
            'worker_startup_ipc_scheduler_residual_ms')
    summary={size:{field:statistics([r[field] for r in all_rows if r['size']==size]) for field in fields}
             for size in ('SMALL','MEDIUM','LARGE')}
    summary['all']= {field:statistics([r[field] for r in all_rows]) for field in fields}
    summary['outcomes']={size:{'successful_noop':sum(r['status']==200 and r['strategy']=='NO_OP' for r in all_rows if r['size']==size),
                'quality_PASS':sum(r['quality']=='PASS' for r in all_rows if r['size']==size),
                'fallbacks':sum(r['fallback']=='RAW_FORWARD' for r in all_rows if r['size']==size)} for size in ('SMALL','MEDIUM','LARGE')}
    summary['method']={'clock':'perf_counter monotonic','provider_network_calls':0,'provider_network_latency_ms':0,
        'transport':'IN_PROCESS_ASGI_WITH_NO_SOCKET_PROVIDER_STUB','configuration_changed':False,
        'durable_reservations_and_telemetry_included':True,'rate_wait_excluded':True,'mock_spend_epoch_reset_between_requests':True,
        'large_mock_input_count':64000,'large_actual_native_counts_from_tranche_exceeded_admission_cap':True,
        'no_op_cause':'UNKNOWN cache; pure planner NO_OP; '+APP_MODULE.__name__,
        'samples_include_first_cold_request_of_each_size':True,'instrumentation':'metadata-only parent and killable child monotonic spans'}
    return all_rows,summary


def main():
    global BetaService,create_app,BetaConfig,APP_MODULE
    parser=argparse.ArgumentParser();parser.add_argument('--samples',type=int,default=100)
    parser.add_argument('--version',choices=('beta1','beta2'),default='beta1')
    parser.add_argument('--state',required=True);args=parser.parse_args()
    if args.samples<1 or args.samples>100:raise ValueError('BENCHMARK_ARGUMENT_INVALID')
    logging.disable(logging.CRITICAL);os.environ['PYTHONDONTWRITEBYTECODE']='1'
    if args.version=='beta2':
        sys.path.insert(0,str(ROOT/'outputs/siriusx-beta2'))
        import siriusx_beta2.app as APP_MODULE
        from siriusx_beta2.app import BetaService,create_app
        from siriusx_beta2.config import BetaConfig
    rows,summary=asyncio.run(run(args.samples,Path(args.state)))
    out=Path(__file__).resolve().parent
    suffix='-beta2' if args.version=='beta2' else ''
    (out/('offline-latency-samples'+suffix+'.json')).write_text(json.dumps(rows,indent=2),encoding='utf-8')
    (out/('offline-latency-summary'+suffix+'.json')).write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary),flush=True)


if __name__=='__main__':main()
