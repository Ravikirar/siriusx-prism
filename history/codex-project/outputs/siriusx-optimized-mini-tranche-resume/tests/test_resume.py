import asyncio
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import httpx
import pytest
from accounting import NativeSpendLedger, Operation
import calibration
import economics_correction as e
import mini_run as base
import mini_policy as policy
import resume_run as run
from test_mini import KEY, Supervisor, handler, generation, Pieces, tokens


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path/'run').mkdir()
    # The archived checkpoint itself remains immutable. The observer source
    # subsequently gained privacy-safe diagnostics; this isolated mock run
    # binds that current source while retaining every historical evidence pin.
    pinned = json.loads((run.HERE/'ORIGINAL_EVIDENCE_SHA256.json').read_text())
    pinned['mini_run.py'] = sha256((run.ORIGINAL/'mini_run.py').read_bytes()).hexdigest()
    (tmp_path/'ORIGINAL_EVIDENCE_SHA256.json').write_text(json.dumps(pinned))
    monkeypatch.setattr(run,'HERE',tmp_path)
    monkeypatch.setattr(base,'HERE',tmp_path)
    monkeypatch.setattr(base,'MAX_OPERATIONS',18)
    monkeypatch.setattr(calibration,'guard',lambda:None)
    return tmp_path, NativeSpendLedger(tmp_path/'spend.sqlite3', e.LIMITS)


def perform(sandbox, responder=handler, supervisor=None):
    return asyncio.run(run.collect(KEY,sandbox[1],supervisor or Supervisor(),
        transport=httpx.MockTransport(responder),pause=0))


def test_complete_remaining_six_mock_preserves_seven_total(sandbox):
    prior = (run.ORIGINAL/'run/operations.json').read_bytes()
    state = perform(sandbox)
    assert state['stage']=='NOT_PASSED' and state['source']=='TEST_DATA'
    assert state['generation_calls_attempted']==state['generation_calls_completed']==6
    assert state['provider_operations']==18 and len(state['pairs'])==3
    assert all(row['completed'] and row['economics']['accepted'] for row in state['pairs'])
    ops = json.loads((sandbox[0]/'run/operations.json').read_text())
    assert run.counts(run.verify_checkpoint()+ops)==(7,6)
    assert (run.ORIGINAL/'run/operations.json').read_bytes()==prior
    for i,label in enumerate(('A','B','C')):
        assert [op['route'] for op in ops[i*6:i*6+6]]==['COUNT','COUNT','DIRECT','COUNT','COUNT','SIRIUSX']
        assert all(op['pair']==label for op in ops[i*6:i*6+6])
    assert Decimal(sandbox[1].snapshot()['lifetime_reserved_usd'])==Decimal('.026370')+e.LIMITS.money('historical_reserved_usd')
    persisted=''.join(path.read_text() for path in (sandbox[0]/'run').glob('*.json'))
    assert KEY not in persisted and 'Atlas' not in persisted and 'नमस्ते' not in persisted


@pytest.mark.parametrize('status',[503,403,429,500])
def test_replacement_direct_error_stops_no_siriusx_no_retry(sandbox,status):
    seen=[]
    def response(request):
        seen.append(request.url.path)
        if request.url.path.endswith(':countTokens'): return handler(request)
        return httpx.Response(status,text=KEY+'秘密',headers={'x-request-id':'opaque-availability'})
    state=perform(sandbox,response)
    assert len(seen)==3 and state['generation_calls_attempted']==1
    assert state['generation_calls_completed']==0 and state['pairs']==[]
    assert state['stop_reason']==('PROVIDER_TRANSIENT_503' if status==503 else 'PROVIDER_HTTP_ERROR')
    assert KEY not in ''.join(path.read_text() for path in (sandbox[0]/'run').glob('*.json'))
    assert Decimal(sandbox[1].snapshot()['beta_reserved_usd'])==Decimal('.004395')


@pytest.mark.parametrize('gate',['margin','removal','usage','cache','quality','timeout','privacy'])
def test_failure_stops_before_optimized_or_later_pairs(sandbox,monkeypatch,gate):
    seen=[]
    def response(request):
        seen.append(request.url.path)
        number=len(seen)
        if gate=='privacy' and number==3:
            def revoked(): raise calibration.Stop('PRIVACY_POLICY_BLOCKED')
            monkeypatch.setattr(calibration,'guard',revoked)
        if request.url.path.endswith(':countTokens'):
            body=json.loads(request.content)['generateContentRequest']
            count=tokens(body)
            if number==4:
                if gate=='margin': count=3301
                if gate=='usage': count=3234
            if number==5 and gate=='removal': count=1500
            return httpx.Response(200,json={'totalTokens':count})
        if gate=='timeout': raise httpx.ReadTimeout(KEY)
        return httpx.Response(200,stream=Pieces(generation(json.loads(request.content),
            quantity=500 if gate=='quality' else 50,cached=1 if gate=='cache' else None)))
    state=perform(sandbox,response)
    assert state['stage']=='STOPPED'
    assert state['generation_calls_attempted']==1
    assert all(row['pair']=='A' for row in state['pairs'])
    assert len(seen)<=5


@pytest.mark.parametrize('gate',['capacity','integrity','latency','economics','optimizer_crash'])
def test_optimizer_gate_failure_never_dispatches_raw_substitute(sandbox,monkeypatch,gate):
    seen=[]
    def response(request): seen.append(request.url.path); return handler(request)
    supervisor=Supervisor(ready=gate!='capacity')
    if gate!='capacity':
        def failed(*args,**kwargs):
            if gate=='optimizer_crash': raise RuntimeError(KEY)
            raise calibration.Stop({'integrity':'QUALITY_INTEGRITY_FAIL','latency':'LATENCY_GATE_FAIL',
                'economics':'FINAL_ECONOMIC_GATE_FAIL'}[gate])
        monkeypatch.setattr(policy,'prepare',failed)
    state=perform(sandbox,response,supervisor)
    assert state['stage']=='STOPPED' and len(seen)==5
    assert state['generation_calls_attempted']==state['generation_calls_completed']==1
    assert not state['pairs'][0]['completed']
    assert KEY not in ''.join(path.read_text() for path in (sandbox[0]/'run').glob('*.json'))


def test_actual_complete_path_latency_gate_withholds_optimized_dispatch(sandbox,monkeypatch):
    # Advance only elapsed optimizer time after real mock prepare; do not loosen 500 ms.
    real_prepare=policy.prepare
    def delayed(*args,**kwargs):
        value=real_prepare(*args,**kwargs)
        monkeypatch.setattr(base,'perf_counter',lambda:perf_counter()+.6)
        return value
    monkeypatch.setattr(policy,'prepare',delayed)
    state=perform(sandbox)
    assert state['stage']=='STOPPED' and state['stop_reason']=='LATENCY_GATE_FAIL'
    assert state['generation_calls_attempted']==1
    ops=json.loads((sandbox[0]/'run/operations.json').read_text())
    assert ops[-1]['route']=='SIRIUSX' and not ops[-1]['attempted']


def test_optimized_provider_error_preserves_direct_and_stops_B_C(sandbox):
    generations=0
    def response(request):
        nonlocal generations
        if not request.url.path.endswith(':countTokens'):
            generations+=1
            if generations==2: return httpx.Response(503,text=KEY)
        return handler(request)
    state=perform(sandbox,response)
    assert state['stop_reason']=='PROVIDER_TRANSIENT_503'
    assert state['generation_calls_attempted']==2 and state['generation_calls_completed']==1
    assert len(state['pairs'])==1 and not state['pairs'][0]['completed']
    assert state['pairs'][0]['direct']['http_status']==200


def test_cap_checks_before_reservation_and_dispatch():
    failed=dict(operation=Operation.GENERATION.value,attempted=True,completed=False)
    completed=dict(operation=Operation.GENERATION.value,attempted=True,completed=True)
    run.check_limits([failed],[completed]*5,generation=True)
    with pytest.raises(calibration.Stop,match='RESUME_CALL_LIMIT'):
        run.check_limits([failed],[completed]*6,generation=True)
    with pytest.raises(calibration.Stop,match='RESUME_CALL_LIMIT'):
        run.check_limits([failed]*7,[],generation=True)
    with pytest.raises(calibration.Stop,match='RESUME_CALL_LIMIT'):
        run.check_limits([failed],[dict(operation=Operation.COUNT.value)]*18,generation=False)
    held=dict(operation=Operation.GENERATION.value,attempted=False,completed=False)
    with pytest.raises(calibration.Stop,match='RESUME_CALL_LIMIT'):
        run.check_limits([failed],[held]*6,generation=True)


def test_existing_tombstone_or_state_prevents_operator_replay(sandbox,monkeypatch):
    folder,_=sandbox
    (folder/'run/manual-start.lock').write_text('')
    monkeypatch.setattr(base,'guard',lambda:pytest.fail('replay must exit before admission'))
    assert run.main()==1


def test_changed_checkpoint_cannot_start(sandbox,monkeypatch):
    folder,_=sandbox
    original=folder/'original'; original.mkdir()
    (original/'sample.json').write_text('{}')
    (folder/'ORIGINAL_EVIDENCE_SHA256.json').write_text(json.dumps({'sample.json':sha256(b'original').hexdigest()}))
    monkeypatch.setattr(run,'ORIGINAL',original)
    with pytest.raises(calibration.Stop,match='RESUME_CHECKPOINT_CHANGED'): run.verify_checkpoint()


def test_operator_START_and_hidden_key_required_before_any_collection(sandbox,monkeypatch):
    folder,ledger=sandbox
    monkeypatch.setattr(base,'verify_preservation',lambda:{'unchanged':True})
    monkeypatch.setattr(run,'NativeSpendLedger',lambda *args:ledger)
    supervisor=Supervisor()
    supervisor.startup=lambda **kwargs:None
    supervisor.close=lambda:None
    monkeypatch.setattr(policy,'ReadyOnlySupervisor',lambda:supervisor)
    monkeypatch.setattr(run,'collect',lambda *args:pytest.fail('provider call before key entry'))
    def cancelled_key(): raise KeyboardInterrupt()
    monkeypatch.setattr(run.count_only,'read_hidden_key',cancelled_key)
    assert run.main()==1 and (folder/'run/manual-start.lock').exists()
    script=(Path(__file__).resolve().parents[1]/'run-resume.ps1').read_text()
    assert "if ($taskAnswer -cne 'START') { exit 1 }" in script
    assert script.index("Read-Host 'Type START")<script.index('& $taskPython')


def test_frozen_limits_retained():
    assert e.LIMITS.maximum_added_latency_ms==500 and e.LIMITS.minimum_duplicate_tokens==2000
    assert e.LIMITS.maximum_total_provider_spend_usd=='1.00'
    assert run.MAX_ATTEMPTS==7 and run.MAX_COMPLETED==6


@pytest.mark.parametrize('mode',['pending','503','mock_complete'])
def test_report_retains_failed_evidence_and_does_not_invent_live_success(sandbox,monkeypatch,mode,capsys):
    import resume_report
    folder,_=sandbox
    monkeypatch.setattr(resume_report,'HERE',folder)
    monkeypatch.setattr(base,'verify_preservation',lambda:{'frozen_preserved':True})
    old_report=(run.ORIGINAL/'OPTIMIZED_MINI_TRANCHE_REPORT.md').read_text(encoding='utf-8')
    (folder/'ORIGINAL_503_REPORT.md').write_text(old_report,encoding='utf-8')
    (folder/'PRIOR_PRIVATE_BETA_REPORT.md').write_text('Retained prior beta evidence',encoding='utf-8')
    if mode=='503':
        def response(request):
            return handler(request) if request.url.path.endswith(':countTokens') else httpx.Response(503,text=KEY)
        perform(sandbox,response)
    if mode=='mock_complete': perform(sandbox)
    summary=resume_report.main()
    text=(folder/'RESUME_REPORT.md').read_text(encoding='utf-8')
    assert old_report in text and KEY not in text and not summary['success']
    assert summary['original_503_classification']=='PROVIDER_TRANSIENT_503'
    assert summary['combined_generation_attempts']=={'pending':1,'503':2,'mock_complete':7}[mode]
    assert summary['combined_generation_completions']==(6 if mode=='mock_complete' else 0)
    assert 'FIRST LIVE OPTIMIZATION: PASSED' not in text
    if mode=='503': assert 'FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY' in capsys.readouterr().out
    if mode=='pending': assert 'MANUAL CONTINUATION: READY FOR OPERATOR START' in text
