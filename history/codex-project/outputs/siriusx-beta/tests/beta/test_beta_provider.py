"""No sockets: native SSE/accounting and provider errors via MockTransport."""
import asyncio
import json
import random

import httpx
import pytest

from siriusx_beta.config import BetaConfig
from siriusx_beta.errors import BetaError, Code
from siriusx_beta.fixtures import EXPECTED
from siriusx_beta import protocol as p
from siriusx_beta.provider import GeminiProvider


def event():
    return {'modelVersion':p.MODEL,'candidates':[{'index':0,'finishReason':'STOP',
        'content':{'parts':[{'text':json.dumps(EXPECTED,ensure_ascii=False)}]}}],
        'usageMetadata':{'promptTokenCount':27000,'candidatesTokenCount':49,'totalTokenCount':27049}}


def wire():return b'data: '+p.encode(event())+b'\r\n\r\n'


def test_every_sse_split_and_seeded_fragmentation_preserves_unicode():
    data=wire()
    for offset in range(len(data)+1):
        parser=p.SSE();parser.feed(data[:offset]);parser.feed(data[offset:]);parser.finish()
        assert json.loads(parser.text)==EXPECTED and parser.counts['cachedContentTokenCount'] is None
    randomizer=random.Random(771)
    for _ in range(100):
        parser=p.SSE();position=0
        while position<len(data):
            end=position+randomizer.randint(1,17);parser.feed(data[position:end]);position=end
        parser.finish();assert json.loads(parser.text)==EXPECTED


@pytest.mark.parametrize('data',[wire()[:-1],wire()[:-20],b'data: {invalid}\n\n',b'data: \xff\n\n',b'data: {}\n\n'])
def test_stream_interruption_or_malformed_never_passes(data):
    parser=p.SSE()
    with pytest.raises(p.Stop):parser.feed(data);parser.finish()


@pytest.mark.parametrize('status',[401,403,429,500,502,302])
def test_provider_failure_status_no_retry_no_secret_echo(status,caplog):
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(status,text='SECRET_UNICODE_秘密')
    async def run():
        provider=GeminiProvider(BetaConfig(),transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(BetaError) as error:await provider.count({},'TEST_KEY_NOT_REAL')
            assert error.value.code==Code.UPSTREAM and str(error.value)=='UPSTREAM_FAILED'
            assert len(calls)==1 and 'x-goog-api-key' not in calls[0].headers
        finally:await provider.close()
    asyncio.run(run());assert 'TEST_KEY' not in caplog.text and 'SECRET_UNICODE' not in caplog.text


@pytest.mark.parametrize('error',[httpx.ReadTimeout('SECRET'),httpx.ConnectError('SECRET'),httpx.ReadError('SECRET')])
def test_provider_timeout_network_failure_fixed_metadata(error,caplog):
    def handler(request):raise error
    async def run():
        provider=GeminiProvider(BetaConfig(),transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(BetaError) as caught:await provider.count({},'TEST_KEY')
            assert 'SECRET' not in str(caught.value)
        finally:await provider.close()
    asyncio.run(run());assert 'SECRET' not in caplog.text


class Fragments(httpx.AsyncByteStream):
    def __init__(self,broken=False):self.closed=False;self.broken=broken
    async def __aiter__(self):
        for byte in wire()[:20] if self.broken else wire():yield bytes([byte])
        if self.broken:raise httpx.ReadError('TEST_DATA_INTERRUPTION_SECRET')
    async def aclose(self):self.closed=True


@pytest.mark.parametrize('broken',[True,False])
def test_native_stream_byte_passthrough_validation_and_cleanup(broken):
    fragments=Fragments(broken)
    def handler(request):return httpx.Response(200,stream=fragments)
    async def run():
        provider=GeminiProvider(BetaConfig(),transport=httpx.MockTransport(handler))
        try:
            if broken:
                with pytest.raises(BetaError):await provider.generate({},'TEST_KEY',True)
            else:
                text,counts,model,ttft,latency=await provider.generate({},'TEST_KEY',True)
                assert json.loads(text)==EXPECTED and counts['promptTokenCount']==27000
                assert model==p.MODEL and 0<=ttft<=latency
        finally:await provider.close()
        assert fragments.closed
    asyncio.run(run())


def test_cancel_native_stream_closes_response_and_scrubs_key():
    async def run():
        entered=asyncio.Event();requests=[]
        class BlockingStream(httpx.AsyncByteStream):
            closed=False
            async def __aiter__(self):
                yield wire()[:8];entered.set();await asyncio.Event().wait()
            async def aclose(self):self.closed=True
        stream=BlockingStream()
        def handler(request):requests.append(request);return httpx.Response(200,stream=stream)
        provider=GeminiProvider(BetaConfig(),transport=httpx.MockTransport(handler))
        task=asyncio.create_task(provider.generate({},'TEST_KEY_NOT_REAL',True))
        await asyncio.wait_for(entered.wait(),1);task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
        assert stream.closed and 'x-goog-api-key' not in requests[0].headers
        await provider.close()
    asyncio.run(run())
