"""Deterministic metadata-only differential corpus; no live provider calls."""
from dataclasses import replace
import json
from pathlib import Path
import random
from uuid import UUID

from siriusx_optimizer import evaluation as old
from siriusx_optimizer.enums import PrivacyStatus
from siriusx_optimizer.fallback import resolve_evaluation
from siriusx_optimizer.provenance import ProvenanceFact, SourceType
from siriusx_beta2 import fixtures as f
from probe_common import Job, fixture, contract, linear_context
from integrity_snapshot import evaluate_representation, semantic_metadata, integrity

HERE = Path(__file__).resolve().parent


def run():
    rng = random.Random(20260927)
    disagreements, count, outcomes = 0, 0, {}
    request, removable = fixture(Job('MEDIUM'))
    config,pricing,caps = contract()
    ctx = linear_context(request,removable,pricing,caps,config.execution_usd_per_second)
    def compare(before,after,options):
        nonlocal count,disagreements
        a,b = old.evaluate_representation(before,after,**options),evaluate_representation(before,after,**options)
        count += 1
        if semantic_metadata(a)!=semantic_metadata(b):
            disagreements+=1
            raise AssertionError('EVALUATOR_SEMANTIC_DISAGREEMENT')
        outcomes[a.status.value]=outcomes.get(a.status.value,0)+1
        for privacy,route in ((PrivacyStatus.ALLOWED,True),(PrivacyStatus.ALLOWED,False),(PrivacyStatus.BLOCKED,True)):
            features=replace(ctx.features,privacy_status=privacy,original_route_allowed=route)
            x=resolve_evaluation(a,features,pricing,caps,ctx.policy,destination_route_allowed=route)
            y=resolve_evaluation(b,features,pricing,caps,ctx.policy,destination_route_allowed=route)
            # Independent decision UUIDs do not alter semantic fallback metadata.
            assert (x.use_optimized,x.fallback_action,x.reason_code)==(y.use_optimized,y.fallback_action,y.reason_code), 'FALLBACK_DISAGREEMENT'
    atoms=['must not include red.','only 50 kg.','-50.25%','2026-09-27','ID-A19 v2.1','{{customer}}',
           '${amount}','without consent!','Atlas नमस्ते🌍 हिन्दी ५०','line\nnext','```py\nx=50\n```','can’t except blue.']
    for index in range(1200):
        text=' '.join(rng.choice(atoms) for _ in range(rng.randrange(1,15)))
        after=text if index%3==0 else text.replace(rng.choice(['50','must','not','Atlas','customer','2026']),rng.choice(['500','may','yes','Beta','user','2027']),1)
        options={'promises_code_integrity':bool(index%2),'protected_anchors':('Atlas',) if index%7==0 else ()}
        compare(text,after,options)
    texts=['{}','{"amount":50}','{"amount":true}','{"x":1,"x":2}','NaN','{"a":',
           '{"type":"object","required":["x"]}','{"type":"number","minimum":0}',
           json.dumps({'text':'must not change 50 kg नमस्ते🌍'}), '[]','null','50','"{{customer}}"']
    for text in texts:
        for opts in ({'require_json_structure':True},{'preserve_json_schema':True},
                {'json_schema':{'type':'object','properties':{'amount':{'type':'integer'}},'required':['amount']}}):
            compare(text,text,opts)
            compare(text,'{}',opts)
    for index in range(30):
        fact=ProvenanceFact(fact_id=UUID(int=index+1,version=4),value='Atlas',source_type=SourceType.USER,
                            source_reference=UUID(int=index+100,version=4),confidence=.8)
        compare('Atlas must not change 50.','Atlas must not change 50.',
                {'original_facts':(fact,),'optimized_facts':(fact,) if index%2 else ()})
    for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
        req,removed=fixture(Job(cohort))
        context=linear_context(req,removed,pricing,caps,config.execution_usd_per_second)
        optimized=f.distinct(req)
        representation=json.dumps(optimized,ensure_ascii=False,sort_keys=True)
        for index in range(20):
            # The entire canonical representation is substantial, not a toy.
            compare(representation,representation,{'require_json_structure':True,
                'promises_code_integrity':True,'protected_anchors':('Atlas','नमस्ते🌍')})
        a,b=f.integrity(req,optimized,context),integrity(req,optimized,context)
        assert semantic_metadata(a)==semantic_metadata(b), 'REQUEST_INTEGRITY_DISAGREEMENT'
        count += 1
    value={'cases':count,'disagreements':disagreements,'fallback_comparisons':(count-3)*3,
        'outcomes':outcomes,'seed':20260927,'live_calls':0,'content_recorded':False}
    (HERE/'differential-results.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    return value


if __name__=='__main__':
    print(json.dumps(run()),flush=True)
