from dataclasses import FrozenInstanceError, replace
import json
import pickle

import pytest
from siriusx_optimizer import evaluation as old
from siriusx_optimizer.enums import QualityStatus
from siriusx_optimizer.strategies.base import clone_payload
from siriusx_optimizer.tool_integrity import validate_tool_chains, ToolProtocol
from siriusx_beta2 import fixtures as f
from probe_common import Job, fixture, contract, linear_context, COHORTS, LAYOUTS
from integrity_snapshot import (evaluate_representation,prepare_integrity_snapshot,prove_delta,
                                integrity,semantic_metadata)
from differential import run as differential_run


def context(request,removable):
    config,pricing,caps=contract()
    return linear_context(request,removable,pricing,caps,config.execution_usd_per_second)


@pytest.mark.parametrize('cohort',COHORTS)
@pytest.mark.parametrize('layout',LAYOUTS)
def test_exact_delta_preserves_reference_and_protected_prefix(cohort,layout):
    request,removable=fixture(Job(cohort,layout))
    ctx=context(request,removable); optimized=f.distinct(request)
    snapshot=prepare_integrity_snapshot(request,ctx)
    delta=prove_delta(snapshot,request,optimized)
    assert delta and len(delta.removed_unit_ids)==len(removable)
    assert delta.authoritative_token_count is None
    assert delta.ordering==delta.retained_unit_ids
    assert snapshot.numeric_values and snapshot.negation_markers and snapshot.hard_constraints
    assert semantic_metadata(f.integrity(request,optimized,ctx))==semantic_metadata(integrity(request,optimized,ctx,snapshot=snapshot))
    assert optimized['messages'][0]==request['messages'][0]
    with pytest.raises(FrozenInstanceError): snapshot.tool_valid=False
    with pytest.raises(TypeError,match='EPHEMERAL'): pickle.dumps(snapshot)
    assert f.SYSTEM not in repr(snapshot) and f.SYSTEM not in repr(snapshot.text_snapshot)


@pytest.mark.parametrize('before,after,options',[
    ('50','500',{}),('50','',{}),('2026-09-27','2026-09-28',{}),('must','may',{}),
    ('include','exclude',{}),('must not include red.','must include red.',{}),
    ('{{customer}}','',{}),('{"x":50}','{"x":',{'require_json_structure':True}),
    ('{"type":"object"}','{"type":"bogus"}',{'preserve_json_schema':True}),
    ('```py\nx=50\n```','```py\nx=500\n```',{'promises_code_integrity':True}),
    ('Atlas 50','Beta 50',{'protected_entities':('Atlas',)}),
    ('५० नमस्ते🌍 must not','५०० नमस्ते🌍 must not',{}),
    ('-50 kg','50 kg',{}),('50%','50',{}),('ID-A19','ID-A91',{}),('v2.1','v2.2',{}),
    ('May 5','June 5',{}),('50°C','50°F',{}),
])
def test_changed_representation_remains_reference_failure(before,after,options):
    a,b=old.evaluate_representation(before,after,**options),evaluate_representation(before,after,**options)
    assert semantic_metadata(a)==semantic_metadata(b)
    assert a.status is QualityStatus.FAIL


@pytest.mark.parametrize('text,options',[
    ('```py\nx=50',{'promises_code_integrity':True}),
    ('{"a":1,"a":2}',{'require_json_structure':True}),
    ('NaN',{'require_json_structure':True}),('missing',{'protected_anchors':('Atlas',)}),
    ('{"type":"bogus"}',{'preserve_json_schema':True}),
    ('{"a":true}',{'json_schema':{'type':'object','properties':{'a':{'type':'integer'}}}}),
])
def test_identity_does_not_skip_self_validity(text,options):
    a,b=old.evaluate_representation(text,text,**options),evaluate_representation(text,text,**options)
    assert semantic_metadata(a)==semantic_metadata(b) and b.status is QualityStatus.FAIL


@pytest.mark.parametrize('kind',('number','date','modal','negation','variable','source','code','schema','tool','prefix'))
def test_request_mutation_never_uses_stale_snapshot(kind):
    request,removed=fixture(Job('MEDIUM'));ctx=context(request,removed)
    snapshot=prepare_integrity_snapshot(request,ctx);candidate=f.distinct(request)
    if kind in ('number','date','modal','negation','variable','code'):
        candidate['retrieved_documents'][0]['content'] += {'number':' 500','date':' 2026-09-28',
            'modal':' may substitute','negation':' include red','variable':'{{lost}}','code':'```bad'}[kind]
    elif kind=='source': candidate['retrieved_documents'][0]['source']='MODEL_HALLUCINATION'
    elif kind=='schema': candidate['response_format']['json_schema']['schema']['type']='bogus'
    elif kind=='tool': candidate['messages'][3]['tool_call_id']='orphan'
    else: candidate['messages'][0]['content']='changed prefix'
    assert prove_delta(snapshot,request,candidate) is None
    def outcome(function):
        try: return ('RESULT',semantic_metadata(function(request,candidate,ctx)))
        except Exception as error: return ('ERROR',type(error),str(error))
    assert outcome(f.integrity)==outcome(lambda a,b,c:integrity(a,b,c,snapshot=snapshot))


def test_changed_original_invalidates_binding():
    request,removed=fixture(Job('MEDIUM'));ctx=context(request,removed)
    snapshot=prepare_integrity_snapshot(request,ctx)
    request['retrieved_documents'][0]['content']+=' altered 500'
    assert prove_delta(snapshot,request,f.distinct(request)) is None


def test_changed_tool_policy_invalidates_snapshot():
    request,removed=fixture(Job('MEDIUM'));ctx=context(request,removed)
    call=clone_payload(request['messages'][2]['tool_calls'][0]);call['id']='second'
    request['messages'][2]['tool_calls'].append(call)
    request['messages'].insert(3,{**clone_payload(request['messages'][3]),'tool_call_id':'second'})
    snapshot=prepare_integrity_snapshot(request,ctx)
    strict=replace(ctx,tool_protocol=ToolProtocol(results_in_call_order=True))
    optimized=f.distinct(request)
    with pytest.raises(f.p.Stop): f.integrity(request,optimized,strict)
    with pytest.raises(f.p.Stop): integrity(request,optimized,strict,snapshot=snapshot)


def test_changed_protection_permissions_use_fresh_check():
    from siriusx_optimizer.strategies import ChunkPermissions
    request,removed=fixture(Job('MEDIUM'));ctx=context(request,removed)
    snapshot=prepare_integrity_snapshot(request,ctx)
    strict=replace(ctx,chunk_permissions=ChunkPermissions(deduplicate_indices=removed,protected_indices=frozenset({1})))
    optimized=f.distinct(request)
    with pytest.raises(ValueError): f.integrity(request,optimized,strict)
    with pytest.raises(ValueError): integrity(request,optimized,strict,snapshot=snapshot)


@pytest.mark.parametrize('mode',('valid','reordered','duplicate','missing','orphan','malformed'))
@pytest.mark.parametrize('ordered',(False,True))
def test_indexed_tool_protocol_parity(mode,ordered):
    request,removed=fixture(Job('MEDIUM'));ctx=context(request,removed)
    call=request['messages'][2]['tool_calls'][0]
    request['messages'][2]['tool_calls'].append({**clone_payload(call),'id':'call_second'})
    request['messages'].insert(4,{**clone_payload(request['messages'][3]),'tool_call_id':'call_second'})
    if mode=='reordered': request['messages'][3:5]=reversed(request['messages'][3:5])
    if mode=='duplicate': request['messages'][2]['tool_calls'][1]['id']='call_synthetic'
    if mode=='missing': request['messages'].pop(4)
    if mode=='orphan': request['messages'][4]['tool_call_id']='orphan'
    if mode=='malformed': request['messages'][2]['tool_calls'][1]['function']['arguments']=None
    ctx=replace(ctx,tool_protocol=ToolProtocol(results_in_call_order=ordered))
    snapshot=prepare_integrity_snapshot(request,ctx)
    assert snapshot.tool_valid==validate_tool_chains(request,ctx.tool_protocol).valid
    optimized=f.distinct(request)
    def outcome(function):
        try:return semantic_metadata(function(request,optimized,ctx))
        except Exception as error:return type(error),str(error)
    assert outcome(f.integrity)==outcome(lambda a,b,c:integrity(a,b,c,snapshot=snapshot))


def test_no_full_numeric_scans_after_exact_identity(monkeypatch):
    text=json.dumps({'evidence':'must not alter 50 kg. '*5000})
    expected=semantic_metadata(old.evaluate_representation(text,text,require_json_structure=True))
    def forbidden(*args):pytest.fail('REDUNDANT_WHOLE_TEXT_SCAN')
    monkeypatch.setattr(old,'_tokens',forbidden)
    monkeypatch.setattr(old,'_clauses',forbidden)
    assert semantic_metadata(evaluate_representation(text,text,require_json_structure=True))==expected


def test_differential_corpus():
    evidence=differential_run()
    assert evidence['cases']>=1300 and evidence['disagreements']==0
