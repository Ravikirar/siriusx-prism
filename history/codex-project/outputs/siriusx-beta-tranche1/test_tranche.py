"""Offline tests only. Synthetic TEST DATA credentials; no provider network."""
import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest

spec=importlib.util.spec_from_file_location('tranche',Path(__file__).with_name('tranche.py'))
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)


def test_plan_exactly_25_unmodified_allowlisted_cases():
    assert len(t.PLAN)==25
    assert {x['case'] for x in t.PLAN}==set(t.f.CASES)
    assert {x['stream'] for x in t.PLAN}=={True,False}
    assert all(set(x)=={'case','stream'} for x in t.PLAN)


def test_verified_configuration_and_frozen_sources_unchanged():
    config,identity=t.verify()
    assert config.model=='gemini-3.1-flash-lite'
    assert identity['version']=='0.1.0-beta.1'
    assert config.money('maximum_total_provider_spend_usd')==1


def test_mutation_rejected_before_native_generation():
    calls=[]
    def respond(request):
        calls.append(request)
        return httpx.Response(200,json={'totalTokens':7000})
    async def run():
        provider=t.ObservedProvider(t.BetaConfig(),transport=httpx.MockTransport(respond))
        provider.begin()
        await provider.count({'TEST_DATA':'original'},'TEST_DATA_SECRET')
        with pytest.raises(t.BetaError):
            await provider.generate({'TEST_DATA':'mutated'},'TEST_DATA_SECRET',False)
        assert len(calls)==1 and not provider.metadata['generation_attempted']
        assert 'TEST_DATA_SECRET' not in json.dumps(provider.metadata)
        await provider.close()
    asyncio.run(run())


def test_missing_cache_does_not_get_normalized_to_zero():
    from siriusx_beta.economics import quote
    q=quote(t.BetaConfig(),27000,17000,0)
    assert not q.accepted and q.reason==t.Code.CACHE
    assert t.Decimal(q.provider_gross_lower_usd)<0


def test_external_authenticated_runner_stream_and_nonstream_offline(tmp_path,monkeypatch):
    state=tmp_path/'beta/run';state.mkdir(parents=True)
    out=tmp_path/'tranche';out.mkdir()
    report=tmp_path/'root/outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
    report.parent.mkdir(parents=True);report.write_text('TEST DATA pre-flight')
    monkeypatch.setattr(t,'ROOT',tmp_path/'root')
    monkeypatch.setattr(t,'BETA',tmp_path/'beta')
    monkeypatch.setattr(t,'OUT',out)
    monkeypatch.setattr(t,'PLAN',({'case':'SMALL_10','stream':False},{'case':'MEDIUM_40','stream':True}))
    async def no_pace(last):pass
    monkeypatch.setattr(t,'pace',no_pace)
    dispatches=[]
    def respond(request):
        dispatches.append(request.url.path)
        if request.url.path.endswith(':countTokens'):
            return httpx.Response(200,json={'totalTokens':7000 if len(dispatches)%3==1 else 6300})
        value={'modelVersion':t.p.MODEL,'candidates':[{'index':0,'finishReason':'STOP','content':{'parts':[
            {'text':json.dumps(t.f.EXPECTED,ensure_ascii=False)}]}}],
            'usageMetadata':{'promptTokenCount':7000,'candidatesTokenCount':49,'totalTokenCount':7049}}
        if request.url.path.endswith(':streamGenerateContent'):
            return httpx.Response(200,content=b'data: '+t.p.encode(value)+b'\n\n',headers={'content-type':'text/event-stream'})
        return httpx.Response(200,json=value)
    old=t.GeminiProvider.__init__
    def initialize(self,config):old(self,config,transport=httpx.MockTransport(respond))
    monkeypatch.setattr(t.GeminiProvider,'__init__',initialize)
    asyncio.run(t.execute('TEST_DATA_SECRET_UNICODE_NOT_REAL',t.BetaConfig()))
    summary=json.loads((out/'summary.json').read_text())
    assert summary['successful']==2 and summary['noop']==2 and summary['provider_gross_saving_usd']=='0'
    assert t.Decimal(summary['modelled_net_saving_usd'])<0
    assert summary['quality_PASS']==2 and len(dispatches)==6
    flags=json.loads((out/'final-controls.json').read_text())
    assert not flags['optimization_enabled'] and not flags['live_approved'] and flags['shutdown']
    auth=json.loads((state/'auth-verifiers.json').read_text())
    assert all(v['revoked'] for v in auth.values())
    for path in (*out.glob('*.json'),*state.glob('*.json'),state/'metadata.jsonl',report):
        assert 'TEST_DATA_SECRET_UNICODE_NOT_REAL' not in path.read_text()
    assert all(e['noop_body_parity'] for e in json.loads((out/'request-observations.json').read_text()))


def test_percentiles_do_not_count_missing_samples():
    assert t.percentile([], .95) is None
    assert t.percentile([4,1,3,2], .5)==2
    assert t.percentile([4,1,3,2], .95)==4


@pytest.mark.parametrize('stop',['UPSTREAM_TIMEOUT','QUALITY_OR_FALLBACK_REVIEW','NOOP_OR_CACHE_POLICY_VIOLATION'])
def test_stop_events_cannot_be_reported_as_passed(stop):
    value=t.aggregate([],[],{'TEST_DATA':'mock'},stop)
    assert value['operational_tranche']=='BLOCKED'
