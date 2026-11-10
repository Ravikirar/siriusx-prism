"""Offline-only adversarial NO_OP checks; no real keys or transports."""
import asyncio
from dataclasses import asdict, replace
from decimal import Decimal
import json
from uuid import uuid4

import httpx
import pytest
import siriusx_beta2.app as module
from siriusx_beta2.app import BetaService, create_app
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2.fixtures import CASES, EXPECTED
from siriusx_beta2.protocol import MODEL
from siriusx_beta.config import BetaConfig as OriginalConfig


class NeverWorker:
    def call(self, *args, **kwargs):
        pytest.fail('UNKNOWN cache NO_OP must not start a transform worker')
    def close(self):
        pass


class Provider:
    def __init__(self):
        self.calls = []
        self.error = None
        self.callback = None
        self.before = 27000
        self.prompt = 27000
        self.output = 49
        self.text = json.dumps(EXPECTED, ensure_ascii=False)
    async def close(self):
        pass
    async def count(self, body, key):
        self.calls.append(('count', body))
        if self.callback:
            self.callback()
        return self.before
    async def generate(self, body, key, stream):
        self.calls.append(('generate', body))
        if self.error:
            raise self.error
        return self.text, {'promptTokenCount':self.prompt, 'cachedContentTokenCount':None,
            'candidatesTokenCount':self.output, 'thoughtsTokenCount':None,
            'totalTokenCount':self.prompt+self.output}, MODEL, None, 0


def setup(tmp_path, config=None):
    provider = Provider()
    service = BetaService(tmp_path, config, provider=provider, supervisor=NeverWorker(),
                          provider_key='TEST_DATA_PROVIDER_KEY_NEVER_NETWORK')
    identity = str(uuid4())
    token = 'TEST_DATA_AUTH_'+'x'*43
    service.auth.enroll(identity, token, CASES)
    service.controls.set(live_approved=True)
    return service, provider, identity, {'Authorization':'Bearer '+identity+'.'+token}


async def send(service, headers, body=None, raw=None):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),
                                base_url='http://offline.test', trust_env=False) as client:
        if raw is not None:
            return await client.post('/v1/chat/completions', headers=headers, content=raw)
        return await client.post('/v1/chat/completions', headers=headers,
                                 json=body if body is not None else {'case':'MEDIUM_40', 'stream':False})


@pytest.mark.parametrize('stream',[False,True])
@pytest.mark.parametrize('bypass',[False,True])
@pytest.mark.parametrize('optimization_enabled',[False,True])
def test_unknown_noop_one_count_original_tools_unicode_and_negative_operating_net(
        tmp_path, stream, bypass, optimization_enabled, monkeypatch):
    service, provider, _, headers = setup(tmp_path)
    service.controls.set(optimization_enabled=optimization_enabled)
    original_plan = module.plan_request
    seen = []
    def planner(features, pricing, capabilities, policy, candidates):
        assert candidates == ()
        assert features.user_bypass is bypass
        assert 'Atlas' not in repr(features)
        assert policy.max_added_latency_ms == 500
        seen.append(features)
        decision = original_plan(features, pricing, capabilities, policy, candidates)
        from siriusx_optimizer.enums import Strategy
        assert decision.selected_strategy is (Strategy.RAW_FORWARD if bypass else Strategy.NO_OP)
        return decision
    monkeypatch.setattr(module,'plan_request',planner)
    def forbidden_scan(*args):
        pytest.fail('duplicate scan is unnecessary after cache UNKNOWN')
    monkeypatch.setattr(module.f,'distinct',forbidden_scan)
    response = asyncio.run(send(service, {**headers,'X-SiriusX-Bypass':str(bypass).lower()},
                                {'case':'MEDIUM_40','stream':stream}))
    assert response.status_code == 200 and len(seen) == 1
    assert [kind for kind,_ in provider.calls] == ['count','generate']
    assert provider.calls[0][1] == provider.calls[1][1]
    native = provider.calls[0][1]
    assert module.f.SYSTEM in native['systemInstruction']['parts'][0]['text']
    assert native['tools'][0]['functionDeclarations'][0]['parameters']['required'] == ['warehouse']
    assert native['contents'][1]['parts'][0]['functionCall']['args'] == {'warehouse':'Atlas'}
    assert native['contents'][2]['parts'][0]['functionResponse']['response']['quantity'] == 50
    assert 'नमस्ते🌍' in response.text
    row = service.journal.records()[0]
    assert row['strategy'] == 'NO_OP' and row['quality_status'] == 'PASS'
    assert row['input_tokens_before'] == row['input_tokens_after'] == 27000
    assert row['cached_input_tokens'] is None and row['duplicate_ratio'] is None
    assert row['provider_gross_saving'] == '0' and Decimal(row['modelled_net_saving']) < 0
    assert row['diagnostic_count_reservations'] == '0.001'
    assert row['optimizer_version'] == '0.1.0-beta.2' and row['transform_latency_ms'] == 0
    assert service.journal.path.name == 'metadata-beta2.jsonl'
    if stream:
        assert response.text.endswith('data: [DONE]\n\n')


@pytest.mark.parametrize('flag,code',[('privacy_allowed',Code.PRIVACY),('route_allowed',Code.ROUTE),
    ('live_approved',Code.LIVE_NOT_APPROVED)])
@pytest.mark.parametrize('bypass',[False,True])
def test_hard_gates_precede_any_provider_call(tmp_path,flag,code,bypass):
    service, provider, _, headers = setup(tmp_path)
    service.controls.set(**{flag:False})
    response = asyncio.run(send(service,{**headers,'X-SiriusX-Bypass':str(bypass).lower()}))
    assert response.status_code == 403 and response.json()['error']['code'] == code
    assert provider.calls == [] and service.ledger.snapshot()['beta_dispatches'] == 0


@pytest.mark.parametrize('flag',['privacy_allowed','route_allowed'])
def test_revocation_after_count_blocks_generation(tmp_path,flag):
    service, provider, _, headers = setup(tmp_path)
    provider.callback = lambda:service.controls.set(**{flag:False})
    response = asyncio.run(send(service,headers))
    assert response.status_code == 403
    assert [kind for kind,_ in provider.calls] == ['count']
    assert service.ledger.snapshot()['beta_dispatches'] == 1


def test_client_revocation_after_count_blocks_generation(tmp_path):
    service, provider, identity, headers = setup(tmp_path)
    provider.callback = lambda:service.auth.revoke(identity)
    assert asyncio.run(send(service,headers)).status_code == 401
    assert [kind for kind,_ in provider.calls] == ['count']


def test_privacy_race_inside_scheduled_dispatch_task_stops_io(tmp_path):
    service, provider, _, headers = setup(tmp_path)
    reserve = service.ledger.reserve
    def raced_reserve(request_id,amount):
        reserve(request_id,amount)
        asyncio.get_running_loop().call_soon(lambda:service.controls.set(privacy_allowed=False))
    service.ledger.reserve = raced_reserve
    assert asyncio.run(send(service,headers)).status_code == 403
    assert provider.calls == [] and service.ledger.snapshot()['beta_dispatches'] == 1


@pytest.mark.parametrize('error',[BetaError(Code.TIMEOUT,504),BetaError(Code.UPSTREAM,502),
                                 RuntimeError('TEST_SECRET_秘密🔐')])
def test_failure_no_retry_no_secret_or_raw_output(tmp_path,error,caplog):
    service, provider, _, headers = setup(tmp_path)
    provider.error = error
    response = asyncio.run(send(service,headers))
    assert response.status_code >= 500 and len(provider.calls) == 2
    assert service.controls.read()['shutdown']
    assert service.journal.records()[0]['fallback_action'] == 'STOP'
    combined = response.text+caplog.text+service.journal.path.read_text()
    assert 'TEST_SECRET' not in combined and headers['Authorization'] not in combined
    assert 'TEST_DATA_PROVIDER_KEY' not in combined


@pytest.mark.parametrize('fault',['numeric','schema','accounting','output_cap'])
def test_bad_quality_or_accounting_output_never_released(tmp_path,fault):
    service, provider, _, headers = setup(tmp_path)
    if fault == 'numeric':
        provider.text = json.dumps({**EXPECTED,'quantity':500})
    elif fault == 'schema':
        provider.text = '{"TEST_SECRET":'
    elif fault == 'accounting':
        provider.prompt = 27001
    else:
        provider.output = 513
    response = asyncio.run(send(service,headers,{'case':'MEDIUM_40','stream':True}))
    assert response.status_code == 502 and 'data:' not in response.text
    assert 'TEST_SECRET' not in response.text+service.journal.path.read_text()
    assert service.controls.read()['shutdown']


@pytest.mark.parametrize('function',['analyze_request','plan_request'])
def test_local_metadata_stage_crash_stops_before_provider(tmp_path,function,monkeypatch):
    service, provider, _, headers = setup(tmp_path)
    def fail(*args,**kwargs):
        raise RuntimeError('TEST_SECRET_秘密')
    monkeypatch.setattr(module,function,fail)
    response = asyncio.run(send(service,headers))
    assert response.status_code == 500 and provider.calls == []
    assert 'TEST_SECRET' not in response.text+service.journal.path.read_text()


@pytest.mark.parametrize('field,limit',[('maximum_request_cost_usd','0.007'),
    ('maximum_hourly_provider_spend_usd','0.007'),('maximum_daily_provider_spend_usd','0.007'),
    ('maximum_total_provider_spend_usd','0.21614973')])
def test_generation_spend_refusal_keeps_count_reservation(tmp_path,field,limit):
    service, provider, _, headers = setup(tmp_path,replace(BetaConfig(),**{field:limit}))
    response = asyncio.run(send(service,headers))
    assert response.status_code == 429
    assert [kind for kind,_ in provider.calls] == ['count']
    assert service.ledger.snapshot()['beta_reserved_usd'] == '0.001'


@pytest.mark.parametrize('body',[b'{',b'null',b'[]',b'\xff',
    b'{"case":"MEDIUM_40","case":"MEDIUM_40","stream":false}',
    b'{"messages":[{"content":"TEST_SECRET"}]}',
    b'{"case":"MEDIUM_40","stream":"true"}'])
def test_malformed_bodies_do_not_reach_provider(tmp_path,body):
    service, provider, _, headers = setup(tmp_path)
    response = asyncio.run(send(service,headers,raw=body))
    assert response.status_code == 400 and provider.calls == []
    assert 'TEST_SECRET' not in response.text+service.journal.path.read_text()


def test_native_original_over_admission_cap_never_generates(tmp_path):
    service, provider, _, headers = setup(tmp_path)
    provider.before = 65001
    assert asyncio.run(send(service,headers)).status_code == 413
    assert [kind for kind,_ in provider.calls] == ['count']


def test_disconnect_during_generation_cancels_io_keeps_spend(tmp_path):
    async def run():
        service, provider, identity, _ = setup(tmp_path)
        entered, closed = asyncio.Event(), asyncio.Event()
        gone = [False]
        async def generate(*args):
            provider.calls.append(('generate',None));entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()
        provider.generate = generate
        async def disconnected():
            return gone[0]
        task = asyncio.create_task(service.run(str(uuid4()),identity,'MEDIUM_40',True,False,disconnected))
        await asyncio.wait_for(entered.wait(),2)
        gone[0] = True
        with pytest.raises(BetaError,match='CLIENT_DISCONNECTED'):
            await asyncio.wait_for(task,1)
        assert closed.is_set() and len(provider.calls) == 2
        assert service.ledger.snapshot()['beta_dispatches'] == 2
    asyncio.run(run())


def test_no_threshold_or_price_change():
    assert asdict(BetaConfig()) == asdict(OriginalConfig())
    assert BetaConfig().maximum_added_latency_ms == 500
    assert BetaConfig().minimum_duplicate_ratio == '0.15'
    assert BetaConfig().maximum_total_provider_spend_usd == '1.00'


def test_shared_ledger_reopen_does_not_reset_version1_reservations(tmp_path):
    from siriusx_beta.controls import SpendLedger as PreviousLedger
    old = PreviousLedger(tmp_path/'spend.sqlite3',OriginalConfig())
    request = str(uuid4());old.admit(request);old.reserve(request,Decimal('0.009'))
    service = BetaService(tmp_path,provider=Provider(),supervisor=NeverWorker())
    assert service.ledger.snapshot() == old.snapshot()
    assert service.ledger.snapshot()['lifetime_reserved_usd'] == '0.21814973'

