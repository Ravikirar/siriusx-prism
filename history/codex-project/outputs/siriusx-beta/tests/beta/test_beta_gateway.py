import asyncio
from dataclasses import asdict, replace
import json
from uuid import uuid4
from types import SimpleNamespace

import httpx
import pytest

from siriusx_beta.app import BetaService, create_app
from siriusx_beta.config import BetaConfig
from siriusx_beta.fixtures import CASES, EXPECTED, fixture
from siriusx_beta.errors import BetaError, Code
from siriusx_beta.protocol import MODEL
from siriusx_beta.worker import transform


class MockProvider:
    def __init__(self, error=None):self.calls=[];self.error=error;self.controls=None
    async def close(self):pass
    async def count(self,native,key):
        self.calls.append(('count',native))
        return 27000 if len(self.calls)==1 else 17000
    async def generate(self,native,key,stream):
        self.calls.append(('generate',native))
        if self.error:raise self.error
        return json.dumps(EXPECTED,ensure_ascii=False),{'promptTokenCount':27000,
            'cachedContentTokenCount':None,'candidatesTokenCount':49,'thoughtsTokenCount':None,'totalTokenCount':27049},MODEL,20.0,50.0


class MockSupervisor:
    def __init__(self,result=None,callback=None):self.result=result;self.callback=callback
    def close(self):pass
    def call(self,spec,value,**kwargs):
        if self.callback:self.callback()
        return self.result or SimpleNamespace(success=True,value=transform(value))


def setup(tmp_path,provider=None,supervisor=None,config=None):
    provider=provider or MockProvider()
    service=BetaService(tmp_path,config,provider=provider,supervisor=supervisor or MockSupervisor(),provider_key='TEST_DATA_KEY_NOT_REAL')
    client,token=str(uuid4()),'TEST_DATA_TOKEN_'+'x'*43
    service.auth.enroll(client,token,CASES)
    return service,provider,{'Authorization':'Bearer '+client+'.'+token}


async def send(service,headers,body=None,**kwargs):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),base_url='http://localhost') as client:
        return await client.post('/v1/chat/completions',headers=headers,json=body or {'case':'MEDIUM_40','stream':False},**kwargs)


def test_preflight_cannot_dispatch_without_live_approval(tmp_path):
    service,provider,headers=setup(tmp_path)
    response=asyncio.run(send(service,headers))
    assert response.status_code==403 and response.json()['error']['code']==Code.LIVE_NOT_APPROVED
    assert provider.calls==[] and service.ledger.snapshot()['beta_dispatches']==0


@pytest.mark.parametrize('flag,code',[('privacy_allowed',Code.PRIVACY),('route_allowed',Code.ROUTE)])
@pytest.mark.parametrize('bypass',[True,False])
def test_privacy_route_gate_before_any_provider_operation(tmp_path,flag,code,bypass):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True,**{flag:False})
    response=asyncio.run(send(service,{**headers,'X-SiriusX-Bypass':str(bypass).lower()}))
    assert response.json()['error']['code']==code and provider.calls==[]


@pytest.mark.parametrize('stream',[True,False])
def test_native_accounting_noop_and_unicode_quality(tmp_path,stream):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers,{'case':'MEDIUM_40','stream':stream}))
    assert response.status_code==200
    assert 'नमस्ते🌍' in response.text
    row=service.journal.records()[0]
    assert row['strategy']=='NO_OP' and row['input_tokens_before']==row['input_tokens_after']==27000
    # Actual wall-clock preparation may itself hit the ceiling under load.
    # Both independent rejection gates must keep the original untouched.
    assert row['reason_code'] in {Code.CACHE,Code.LATENCY} and row['cached_input_tokens'] is None
    assert float(row['candidate_net_saving'])<0
    assert float(row['modelled_net_saving'])<0 and row['provider_gross_saving']=='0'
    assert row['diagnostic_count_reservations']=='0.002'
    assert [c[0] for c in provider.calls]==['count','count','generate']
    if stream:assert response.text.endswith('data: [DONE]\n\n')


def test_one_command_rollback_bypass_only_one_count(tmp_path):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True,optimization_enabled=False)
    response=asyncio.run(send(service,headers))
    assert response.status_code==200 and len(provider.calls)==2
    assert service.journal.records()[0]['strategy']=='NO_OP'


@pytest.mark.parametrize('kind',['optimizer','evaluator','quality'])
def test_failure_frozen_raw_fallback_only_allowed(tmp_path,kind):
    if kind=='optimizer':result=SimpleNamespace(success=False)
    else:result=SimpleNamespace(success=True,value={'quality':'UNKNOWN' if kind=='evaluator' else 'FAIL',
        'reason':Code.EVALUATOR.value if kind=='evaluator' else Code.QUALITY.value})
    service,provider,headers=setup(tmp_path,supervisor=MockSupervisor(result=result))
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code==200
    row=service.journal.records()[0]
    assert row['strategy']=='NO_OP' and row['fallback_action']=='RAW_FORWARD'
    assert provider.calls[-1][1]==provider.calls[0][1]
    if kind=='quality':assert service.controls.read()['shutdown']


@pytest.mark.parametrize('flag',['privacy_allowed','route_allowed'])
def test_optimizer_or_evaluator_crash_cannot_bypass_revoked_privacy(tmp_path,flag):
    service,provider,headers=setup(tmp_path)
    service.supervisor=MockSupervisor(result=SimpleNamespace(success=False),
        callback=lambda:service.controls.set(**{flag:False}))
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code==403 and not any(c[0]=='generate' for c in provider.calls)


@pytest.mark.parametrize('error',[BetaError(Code.TIMEOUT,504),BetaError(Code.UPSTREAM,502),RuntimeError('TEST_SECRET_秘密')])
def test_provider_failure_is_not_retried_and_secret_never_in_errors(tmp_path,error,caplog):
    service,provider,headers=setup(tmp_path,provider=MockProvider(error))
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code>=500 and len(provider.calls)==3
    assert 'TEST_SECRET' not in response.text+caplog.text+service.journal.path.read_text()
    assert service.ledger.snapshot()['beta_dispatches']==3


def test_spend_cap_precedes_provider_dispatch(tmp_path):
    cfg=replace(BetaConfig(),maximum_hourly_provider_spend_usd='0.0009')
    service,provider,headers=setup(tmp_path,config=cfg)
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code==429 and response.json()['error']['code']==Code.SPEND_LIMIT and provider.calls==[]


@pytest.mark.parametrize('body',[{},[],{'messages':[{'content':'SECRET_秘密'}]}, {'case':'MEDIUM_40','stream':'true'},
    {'case':'MEDIUM_40','stream':False,'api_key':'SECRET'}, {'case':'PRIVATE_CUSTOMER','stream':False}])
def test_malformed_and_customer_content_never_reach_provider(tmp_path,body):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),base_url='http://localhost') as client:
            return await client.post('/v1/chat/completions',headers=headers,json=body)
    response=asyncio.run(run())
    assert response.status_code in {400,403} and provider.calls==[]
    assert 'SECRET' not in response.text+service.journal.path.read_text()


def test_no_auth_in_query_no_anonymous_metrics_no_other_client_records(tmp_path):
    service,provider,headers=setup(tmp_path)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),base_url='http://localhost') as client:
            assert (await client.get('/beta/metadata')).status_code==401
            assert (await client.get('/beta/metadata?token=secret',headers=headers)).status_code==401
            response=await client.get('/beta/metadata',headers=headers)
            assert response.status_code==200 and response.json()['records']==[]
            home=await client.get('/')
            assert 'Metadata only' in home.text and 'secret' not in home.text.lower()
    asyncio.run(run())


def test_client_disconnect_before_generation_stops_without_retry(tmp_path):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True)
    async def disconnected():return True
    with pytest.raises(BetaError,match='CLIENT_DISCONNECTED'):
        asyncio.run(service.run(str(uuid4()),headers['Authorization'].split(' ')[1].split('.')[0],
            'MEDIUM_40',True,False,disconnected))
    assert not any(c[0]=='generate' for c in provider.calls)


def test_revocation_during_preparation_blocks_generation(tmp_path):
    service,provider,headers=setup(tmp_path)
    client=headers['Authorization'].split(' ')[1].split('.')[0]
    service.supervisor=MockSupervisor(result=SimpleNamespace(success=False),callback=lambda:service.auth.revoke(client))
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code==401 and [c[0] for c in provider.calls]==['count']


def test_privacy_blocks_are_recorded_without_body_or_credentials(tmp_path):
    service,provider,headers=setup(tmp_path)
    service.controls.set(privacy_allowed=False)
    response=asyncio.run(send(service,headers))
    assert response.status_code==403
    row=service.journal.records()[0]
    assert row['strategy']=='STOP' and row['reason_code']==Code.PRIVACY
    assert 'Authorization' not in service.journal.path.read_text()


def test_duplicate_json_fields_and_seeded_malformed_payloads(tmp_path):
    service,provider,headers=setup(tmp_path)
    service.controls.set(live_approved=True)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),base_url='http://localhost') as client:
            bodies=[b'{"case":"MEDIUM_40","case":"MEDIUM_40","stream":false}',b'\xff',b'{',b'[[]]',b'null']
            for index,body in enumerate(bodies):
                # New enrolled client per input prevents rate limiting from
                # concealing parser outcomes in this deterministic fuzz probe.
                identity=str(uuid4());token='TEST_DATA_FUZZ_'+'x'*43
                service.auth.enroll(identity,token,CASES)
                response=await client.post('/v1/chat/completions',content=body,
                    headers={'Authorization':'Bearer '+identity+'.'+token})
                assert response.status_code==400
            assert provider.calls==[]
    asyncio.run(run())


def test_disconnect_during_generation_cancels_io_retains_reservation(tmp_path):
    async def run():
        entered=asyncio.Event();gone=[False];closed=[False]
        class SlowProvider(MockProvider):
            async def generate(self,native,key,stream):
                self.calls.append(('generate',native));entered.set()
                try:await asyncio.Event().wait()
                finally:closed[0]=True
        service,provider,headers=setup(tmp_path,provider=SlowProvider())
        service.controls.set(live_approved=True)
        async def disconnected():return gone[0]
        identity=headers['Authorization'].split(' ')[1].split('.')[0]
        task=asyncio.create_task(service.run(str(uuid4()),identity,'MEDIUM_40',True,False,disconnected))
        await asyncio.wait_for(entered.wait(),5)
        gone[0]=True
        with pytest.raises(BetaError,match='CLIENT_DISCONNECTED'):await asyncio.wait_for(task,1)
        assert closed[0] and service.ledger.snapshot()['beta_dispatches']==3
        assert len(provider.calls)==3
    asyncio.run(run())


def test_privacy_revocation_in_dispatch_task_scheduling_gap_stops_io(tmp_path):
    async def run():
        service,provider,headers=setup(tmp_path)
        service.controls.set(live_approved=True)
        original_reserve=service.ledger.reserve
        def reserve(request_id,amount):
            original_reserve(request_id,amount)
            # Runs before the newly scheduled provider task, but after the
            # parent's synchronous check following reservation.
            asyncio.get_running_loop().call_soon(lambda:service.controls.set(privacy_allowed=False))
        service.ledger.reserve=reserve
        async def disconnected():return False
        identity=headers['Authorization'].split(' ')[1].split('.')[0]
        with pytest.raises(BetaError,match='PRIVACY_POLICY_BLOCKED'):
            await service.run(str(uuid4()),identity,'MEDIUM_40',True,False,disconnected)
        assert provider.calls==[] and service.ledger.snapshot()['beta_dispatches']==1
    asyncio.run(run())
