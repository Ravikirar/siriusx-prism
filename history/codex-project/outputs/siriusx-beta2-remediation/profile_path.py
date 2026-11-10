"""Offline-only 4-cohort stage profile. No real provider or listening socket.

The dedup path is a sealed mock subclass, not a live route or beta feature.
Its native-shaped counts are deterministic TEST DATA: UTF-8 bytes / 5.
"""
import argparse
import ast
import asyncio
from contextlib import nullcontext
from contextvars import ContextVar
from dataclasses import asdict,replace
from decimal import Decimal
import inspect
import json
import logging
import math
from pathlib import Path
import sys
import traceback
from time import perf_counter,process_time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'outputs/siriusx-beta2'),str(ROOT/'outputs/siriusx-beta'),
              str(ROOT/'outputs/siriusx-beta-remediation')]
from stage_meter import StageMeter
import siriusx_beta2.app as module
from siriusx_beta2.app import BetaService
from siriusx_beta2.config import BetaConfig
from siriusx_beta2 import fixtures as f
from siriusx_beta2.errors import BetaError,Code
from siriusx_beta2.telemetry import record
from siriusx_beta2.cache_applicability import (CacheRules,CacheRequestMetadata,EvidenceSource,classify_cache)
from siriusx_optimizer.contracts import ProviderCapabilities,ProviderPricing
from siriusx_optimizer.analyzer import analyze_request,AnalysisContext
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.enums import PrivacyStatus,Strategy,ReasonCode
from siriusx_optimizer.planner import plan_request,fallback_decision
from siriusx_optimizer.plugins import PluginSpec
from siriusx_optimizer.strategy_estimator import StrategyProjection,estimate_strategy
from siriusx_beta2.economics import quote_uncached

TRACE=ContextVar('numeric_trace',default=None)
STAGES=('authentication','request_validation','serialization_deserialization','provider_capability_lookup',
    'pricing_lookup','token_counting','request_analysis','duplicate_detection','planner','policy_checks',
    'economic_estimation','post_transform_repricing','integrity_evaluation','telemetry_write',
    'dashboard_publication','process_ipc','object_copying','strategy_execution','spend_control')


class Trace:
    def __init__(self,profile=True):
        self.meter=StageMeter();self.points={};self.child={};self.mock_wall=0;self.mock_cpu=0;self.error=None
        self.profile=profile;self.worker_quality='NOT_RUN';self.worker_repriced=False
        self.ipc_wall_ms=0;self.worker_transform_ms=None
    def point(self,label):
        self.points[label]=perf_counter()


def span(label):
    return TRACE.get().meter.span(label) if TRACE.get().profile else nullcontext()


def error_location():
    # No exception message, local variables, raw stack or payload. Static
    # function/line locations only, for debugging this offline harness.
    value=sys.exception()
    TRACE.get().error={'type':type(value).__name__,
        'locations':[(frame.name,frame.lineno) for frame in traceback.extract_tb(value.__traceback__)]}


class MockProvider:
    """No caching mechanism or socket. Rule source is LOCAL_MOCK, not Gemini."""
    def __init__(self):
        self.calls=[]
    async def close(self):
        pass
    async def count(self,body,key):
        t=TRACE.get();w,c=perf_counter(),process_time()
        # Values arise independently from the forwarded UTF-8 body, never from
        # the requested saving or a fixed correction to Gemini usage.
        count=math.ceil(len(module.p.encode(body))/5)
        self.calls.append('count')
        t.mock_wall+=(perf_counter()-w)*1000;t.mock_cpu+=(process_time()-c)*1000
        return count
    async def generate(self,body,key,stream):
        t=TRACE.get();t.point('provider_start');w,c=perf_counter(),process_time()
        count=math.ceil(len(module.p.encode(body))/5)
        text=json.dumps(f.EXPECTED,ensure_ascii=False)
        counts={'promptTokenCount':count,'cachedContentTokenCount':None,'candidatesTokenCount':49,
                'thoughtsTokenCount':None,'totalTokenCount':count+49}
        self.calls.append('generate');duration=(perf_counter()-w)*1000
        t.mock_wall+=duration;t.mock_cpu+=(process_time()-c)*1000;t.point('provider_done')
        return text,counts,BetaConfig().model,None,duration


MOCK_RULES=CacheRules('LOCAL_MOCK',BetaConfig().model,'SEALED_OFFLINE',EvidenceSource.LOCAL_MOCK_IMPLEMENTATION,
                    verified=True,implicit_supported=False,explicit_supported=False)


class OfflineDedupeService(BetaService):
    """Test-only complete dedup pipeline, including real isolated supervision."""
    worker_module='profile_worker'
    async def run(self,rid,client,case,stream,bypass,disconnected,*,request_started=None):
        if not isinstance(self.provider,MockProvider):
            raise BetaError(Code.PRIVACY,403)
        started=request_started if request_started is not None else perf_counter()
        self.controls.check(require_live=True);self.ledger.admit(rid)
        nonce='a'*32;original,_=f.fixture(case,nonce);native=f.native(f.render(original))
        before=await self.dispatch(rid,self.config.money('count_reservation_usd'),
            lambda:self.provider.count(native,self._provider_key),client_id=client,case=case,disconnected=disconnected)
        if before>self.config.maximum_request_tokens:
            raise BetaError(Code.INVALID_REQUEST,413)
        classification=classify_cache(CacheRequestMetadata('LOCAL_MOCK',self.config.model,'SEALED_OFFLINE',
            input_tokens=before,exact_input_count=True,explicit_cache_attached=False),MOCK_RULES)
        assert classification.missing_accounting_bypass_allowed and not classification.live_evidence
        outcome=await asyncio.to_thread(self.supervisor.call,PluginSpec(module=self.worker_module,function='transform'),
            {'case':case,'nonce':nonce,'before_tokens':before,'after_tokens':int(before*.6),'config':asdict(self.config)})
        quality=outcome.success and outcome.value.get('quality')=='PASS'
        optimized=f.distinct(original) if quality else original
        candidate=f.native(f.render(optimized))
        after=await self.dispatch(rid,self.config.money('count_reservation_usd'),
            lambda:self.provider.count(candidate,self._provider_key),client_id=client,case=case,disconnected=disconnected)
        # Frozen analyzer/planner gets derived metadata only. Native mock total
        # replaces only total/dynamic framing; per-field estimates stay declared.
        with span('provider_capability_lookup'):
            caps=ProviderCapabilities(provider='LOCAL_MOCK',model=self.config.model,supports_prompt_cache=False,
                supports_native_compaction=False,supports_streaming=True,supports_tools=True,supports_vision=False,
                context_window=1048576,cache_minimum_tokens=0,cache_requires_exact_prefix=False)
        with span('pricing_lookup'):
            pricing=ProviderPricing(provider='LOCAL_MOCK',model=self.config.model,input_cost_per_million=.25,
                cached_input_cost_per_million=.025,output_cost_per_million=1.5)
        rules=replace(default_policy(),minimum_net_saving_usd=float(self.config.minimum_modelled_net_saving_usd),
            minimum_net_saving_percent=float(self.config.minimum_modelled_net_saving_percent),
            max_added_latency_ms=500,allow_context_pruning=False,allow_semantic_compression=False,allow_model_routing=False)
        with span('request_analysis'):
            features=analyze_request(original,capabilities=caps,policy=rules,
                context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED,original_route_allowed=True))
            features=replace(features,original_input_tokens=before,dynamic_tokens=before-features.stable_prefix_tokens)
        added=(perf_counter()-started)*1000-TRACE.get().mock_wall
        with span('post_transform_repricing'):
            q=quote_uncached(self.config,before,after,added,classification,
                quality='PASS' if quality else 'UNKNOWN').metadata()
        if quality:
            with span('economic_estimation'):
                estimate=estimate_strategy(features,pricing,caps,rules,StrategyProjection(strategy=Strategy.DEDUPLICATE,
                    input_tokens=after,output_tokens=512,cacheable_input_tokens=0,cache_hit_probability=0,
                    infrastructure_cost_usd=float(Decimal(q['execution_usd'])+Decimal('.002')),
                    added_latency_ms=added,latency_cost_per_ms_usd=.000001,quality_failure_probability=0,quality_confidence=1))
            with span('planner'):
                decision=plan_request(features,pricing,caps,rules,(estimate,))
        else:
            with span('planner'):
                decision=fallback_decision(features,pricing,caps,rules,ReasonCode.QUALITY_BELOW_FLOOR)
        use=quality and q['accepted'] and decision.selected_strategy is Strategy.DEDUPLICATE
        forwarded=candidate if use else native
        reserve=(Decimal(after if use else before)*self.config.money('input_usd_per_million')+
                 512*self.config.money('output_usd_per_million'))/1000000
        text,counts,model,ttft,provider_ms=await self.dispatch(rid,reserve,
            lambda:self.provider.generate(forwarded,self._provider_key,stream),client_id=client,case=case,disconnected=disconnected)
        with span('integrity_evaluation'):
            if counts['promptTokenCount']!=(after if use else before) or not f.output_quality(text):
                raise BetaError(Code.QUALITY,502)
        elapsed=(perf_counter()-started)*1000
        self.journal.write(record(rid,client,strategy='DEDUPLICATE' if use else 'NO_OP',
            reason_code=Code.ACCEPTED.value if use else Code.LATENCY.value if added>500 else Code.SAVING.value,
            input_tokens_before=before,input_tokens_after=after if use else before,
            duplicate_tokens_removed=before-after if use else 0,duplicate_ratio=q['duplicate_ratio'],
            provider_cost_before=q['baseline_lower_usd'],provider_cost_after=q['optimized_upper_usd'] if use else q['baseline_lower_usd'],
            provider_gross_saving=q['provider_gross_lower_usd'] if use else '0',execution_cost=q['execution_usd'],
            diagnostic_count_reservations='0.002',modelled_net_saving=q['modelled_net_lower_usd'] if use else '-0.002',
            added_latency_ms=added,total_latency_ms=elapsed,quality_status='PASS',
            fallback_action='RAW_FORWARD' if not quality else 'NONE',**classification.metadata()))
        return text,counts,model


def measured_app(service,profile=True):
    # Instrument only the inline envelope validation in an in-memory AST copy.
    # No application source file is edited or replaced by this profiler.
    tree=ast.parse(inspect.getsource(module.create_app))
    class Envelope(ast.NodeTransformer):
        def visit_AsyncFunctionDef(self,node):
            if node.name!='completion':
                return self.generic_visit(node)
            class Wrap(ast.NodeTransformer):
                def visit_Try(self,node):
                    self.generic_visit(node)
                    for handler in node.handlers:
                        if isinstance(handler.type,ast.Name) and handler.type.id=='Exception':
                            handler.body.insert(0,ast.Expr(ast.Call(ast.Name('_profile_error',ast.Load()),[],[])))
                    if any(isinstance(v,ast.FunctionDef) and v.name=='pairs' for v in node.body):
                        node.body=[ast.With(items=[ast.withitem(ast.Call(ast.Name('_profile_span',ast.Load()),
                            [ast.Constant('request_validation')],[]),None)],body=node.body)]
                    return node
            return Wrap().visit(node)
    tree=Envelope().visit(tree);ast.fix_missing_locations(tree)
    namespace=dict(module.__dict__);namespace['_profile_span']=span;namespace['_profile_error']=error_location
    exec(compile(tree,'<offline_envelope_measurement>','exec'),namespace)
    app=namespace['create_app'](service) if profile else module.create_app(service)
    class Observed:
        async def __call__(self,scope,receive,send):
            t=TRACE.get();t.point('arrival')
            async def watched(message):
                if message['type']=='http.response.body':
                    if 'first_body' not in t.points:t.point('first_body')
                    if not message.get('more_body',False):t.point('final_body')
                await send(message)
            return await app(scope,receive,watched)
    return Observed()


def stats(values):
    values=sorted(values)
    return {name:values[max(0,math.ceil(len(values)*p)-1)] for name,p in
            (('median',.5),('p90',.9),('p95',.95),('p99',.99))}


async def bench(cohort,samples,directory,profile=True):
    import httpx
    import siriusx_optimizer.analyzer as analyzer
    import siriusx_optimizer.structure as structure
    provider=MockProvider();cls=OfflineDedupeService if cohort=='DEDUPE' else BetaService
    service=cls(directory/cohort,provider=provider,provider_key='TEST_DATA_ONLY',config=BetaConfig())
    if not profile and cohort=='DEDUPE':service.worker_module='siriusx_beta2.worker'
    identity,token=str(uuid4()),'TEST_DATA_'+'x'*43
    service.auth.enroll(identity,token,f.CASES);service.controls.set(live_approved=True)
    originals=[]
    items=[(service,'authorize','authentication'),(service.auth,'_hash','authentication_kdf'),
        (service.controls,'check','policy_checks'),(service.auth,'authorize_client','policy_checks'),
        (service.parent_ledger,'check','policy_checks'),(service.ledger,'admit','spend_control'),
        (service.ledger,'reserve','spend_control'),(service.journal,'write','telemetry_write'),
        (module,'ProviderPricing','pricing_lookup'),(module,'ProviderCapabilities','provider_capability_lookup'),
        (module,'analyze_request','request_analysis'),(analyzer,'inspect_structure','request_analysis'),
        # Measure at the call site without replacing sealed tokenizer methods.
        (structure,'invoke_method','token_counting'),(structure,'_json_count','serialization_deserialization'),
        (module.f,'render','serialization_deserialization'),(module.f,'native','serialization_deserialization'),
        (module.f,'fixture','object_copying'),(module.f,'distinct','duplicate_detection'),
        (module.JSONResponse,'render','serialization_deserialization'),
        (module,'plan_request','planner'),(module,'quote','economic_estimation'),
        (module.f,'output_quality','integrity_evaluation')]
    for obj,name,label in (items if profile else []):
        old=getattr(obj,name);originals.append((obj,name,old))
        def wrap(operation,tag):
            def call(*args,**kwargs):
                t=TRACE.get()
                if t is None:return operation(*args,**kwargs)
                with t.meter.span(tag):return operation(*args,**kwargs)
            return call
        setattr(obj,name,wrap(old,label))
    original_call=service.supervisor.call
    def supervised(*args,**kwargs):
        t=TRACE.get();ipc_started=perf_counter()
        with span('process_ipc'):
            outcome=original_call(*args,**kwargs)
        t.ipc_wall_ms=(perf_counter()-ipc_started)*1000
        if outcome.success:
            value=dict(outcome.value);t.child=value.pop('offline_stage_profile',{})
            t.worker_quality=value.get('quality','UNKNOWN');t.worker_repriced=value.get('post_execution_repriced',False)
            t.worker_transform_ms=value.get('transform_ms')
            outcome=replace(outcome,value=value)
        return outcome
    service.supervisor.call=supervised
    rows=[]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=measured_app(service,profile)),
            base_url='http://offline.test',trust_env=False,
            headers={'Authorization':'Bearer '+identity+'.'+token}) as client:
            for i in range(samples):
                with service.ledger._connect() as db:
                    db.execute('DELETE FROM dispatch');db.execute('DELETE FROM admission')
                service.admission.rates.clear();provider.calls.clear()
                trace=Trace(profile);current=TRACE.set(trace);cpu=process_time()
                response=await client.post('/v1/chat/completions',json={'case':('LARGE' if cohort=='DEDUPE' else cohort)+'_40','stream':bool(i%2)})
                compute=(process_time()-cpu)*1000;TRACE.reset(current)
                row=service.journal.records()[-1];m=trace.meter.metadata()
                stages={k:m['wall_ms'].get(k,0)+trace.child.get('wall_ms',{}).get(k,0) for k in STAGES}
                cpus={k:m['cpu_ms'].get(k,0)+trace.child.get('cpu_ms',{}).get(k,0) for k in STAGES}
                stages['authentication']+=m['wall_ms'].get('authentication_kdf',0)
                cpus['authentication']+=m['cpu_ms'].get('authentication_kdf',0)
                wall=(trace.points['final_body']-trace.points['arrival'])*1000-trace.mock_wall
                child_wall=sum(trace.child.get('wall_ms',{}).values())
                # The parent IPC wait includes child elapsed; avoid counting the
                # same time twice when presenting the exclusive stage chain.
                stages['process_ipc']=max(0,stages['process_ipc']-child_wall)
                rows.append({'cohort':cohort,'sample':i+1,'stream':bool(i%2),'status':response.status_code,
                    'strategy':row['strategy'],'quality':row['quality_status'],'fallback':row['fallback_action'],
                    'local_ms':wall,'local_cpu_ms':compute-trace.mock_cpu+sum(trace.child.get('cpu_ms',{}).values()),
                    'stage_wall_ms':stages,'stage_cpu_ms':cpus,'parent_calls':m['calls'],
                    'worker_calls':trace.child.get('calls',{}),'input_tokens':row['input_tokens_before'],
                    'worker_quality':trace.worker_quality,'worker_repriced':trace.worker_repriced,
                    'supervised_wall_ms':trace.ipc_wall_ms,'worker_transform_ms':trace.worker_transform_ms,
                    'forwarded_tokens':row['input_tokens_after'],'net_usd':row['modelled_net_saving'],
                    'mock_requests':len(provider.calls),'network_calls':0})
                if response.status_code!=200:
                    print(json.dumps({'offline_harness_error':trace.error,'code':row['reason_code']}),flush=True)
                    raise ValueError('OFFLINE_PROFILE_INVALID_REQUEST_FAILED')
                if (i+1)%25==0:
                    print(json.dumps({'cohort':cohort,'done':i+1,'latest_local_ms':round(wall,3)}),flush=True)
    finally:
        for obj,name,old in reversed(originals):setattr(obj,name,old)
        service.supervisor.call=original_call;await service.close()
    return rows


async def run(samples,state,profile=True):
    rows=[]
    for cohort in ('SMALL','MEDIUM','LARGE','DEDUPE'):
        rows.extend(await bench(cohort,samples,state,profile))
    summary={}
    for cohort in ('SMALL','MEDIUM','LARGE','DEDUPE'):
        part=[r for r in rows if r['cohort']==cohort]
        summary[cohort]={'samples':len(part),'local_wall_ms':stats([r['local_ms'] for r in part]),
            'local_cpu_ms':stats([r['local_cpu_ms'] for r in part]),
            'stages':{name:{'wall_ms':stats([r['stage_wall_ms'][name] for r in part]),
                           'cpu_ms':stats([r['stage_cpu_ms'][name] for r in part])} for name in STAGES},
            'successes':sum(r['status']==200 for r in part),'quality_pass':sum(r['quality']=='PASS' for r in part),
            'deduplicated':sum(r['strategy']=='DEDUPLICATE' for r in part),
            'worker_quality_pass':sum(r['worker_quality']=='PASS' for r in part),
            'worker_repriced':sum(r['worker_repriced'] for r in part),
            'margin_below_500_ms':500-stats([r['local_ms'] for r in part])['p95']}
    summary['method']={'network_calls':0,'same_auth_parameters':True,'rate_wait_excluded':True,
        'mock_spend_reset_outside_timer':True,'large_and_dedupe_native_counts':'DETERMINISTIC_TEST_DATA_UTF8_BYTES_DIVIDED_BY_5',
        'first_cold_samples_included':True,'durable_spend_and_telemetry_included':True,
        'cpu_clock':'process_time_ns; Windows granularity may round short stages to zero',
        'dedupe_service':'SEALED_OFFLINE_SUBCLASS_NOT_LIVE_GATEWAY','dedupe_isolated_worker_retained':True}
    from siriusx_beta2 import kdf
    summary['method']['scrypt_backend']='cryptography50.0.1' if kdf.ACCELERATED else 'hashlib'
    summary['method']['instrumentation_included_in_wall_time']=profile
    summary['method']['worker_stage_instrumentation']=profile
    summary['method']['cpu_scope']='PARENT_PLUS_WORKER' if profile else 'PARENT_ONLY'
    summary['method']['dashboard_publication_in_request_path']=False
    return rows,summary


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--samples',type=int,default=100)
    parser.add_argument('--state',required=True);parser.add_argument('--label',required=True)
    parser.add_argument('--qualify',action='store_true');args=parser.parse_args()
    if args.samples<1 or args.samples>100 or not args.label.replace('-','').isalnum():
        raise ValueError('PROFILE_ARGUMENT_INVALID')
    logging.disable(logging.CRITICAL)
    rows,summary=asyncio.run(run(args.samples,Path(args.state),profile=not args.qualify))
    here=Path(__file__).resolve().parent
    for name,value in [('samples',rows),('summary',summary)]:
        (here/(args.label+'-'+name+'.json')).write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(json.dumps({k:v.get('local_wall_ms') for k,v in summary.items() if k!='method'}),flush=True)

