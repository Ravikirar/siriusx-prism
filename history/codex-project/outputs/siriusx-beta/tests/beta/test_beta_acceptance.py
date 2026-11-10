"""Positive-path and rollback-race tests use explicitly fictitious TEST DATA rates."""
import asyncio
from dataclasses import replace
from decimal import Decimal
import json

from test_beta_gateway import MockProvider, setup, send
from siriusx_beta.config import BetaConfig
from siriusx_beta.fixtures import EXPECTED
from siriusx_beta.protocol import MODEL


class ProfitableTestProvider(MockProvider):
    async def count(self,native,key):
        self.calls.append(('count',native))
        return 65000 if len(self.calls)==1 else 30000

    async def generate(self,native,key,stream):
        tokens=65000 if native==self.calls[0][1] else 30000
        self.calls.append(('generate',native))
        return json.dumps(EXPECTED,ensure_ascii=False),{'promptTokenCount':tokens,'cachedContentTokenCount':0,
            'candidatesTokenCount':49,'thoughtsTokenCount':0,'totalTokenCount':tokens+49},MODEL,20.0,50.0


def test_positive_native_reprice_quality_gates_dispatch_dedup(tmp_path):
    # This mock model has NO cached discount. It does not represent Gemini's
    # configured rate and cannot make a real beta request cache-eligible.
    config=replace(BetaConfig(),cached_input_usd_per_million='0.25',maximum_added_latency_ms=5000)
    service,provider,headers=setup(tmp_path,config=config,provider=ProfitableTestProvider())
    service.controls.set(live_approved=True)
    response=asyncio.run(send(service,headers))
    assert response.status_code==200
    row=service.journal.records()[0]
    assert row['strategy']=='DEDUPLICATE' and row['quality_status']=='PASS'
    assert row['input_tokens_after']==30000 and row['input_tokens_before']==65000
    assert Decimal(row['modelled_net_saving'])>0
    assert Decimal(row['duplicate_ratio'])==Decimal(35000)/Decimal(65000)
    assert provider.calls[-1][1]==provider.calls[1][1]


def test_rollback_after_reservation_never_dispatches_stale_optimized_body(tmp_path):
    config=replace(BetaConfig(),cached_input_usd_per_million='0.25',maximum_added_latency_ms=5000)
    service,provider,headers=setup(tmp_path,config=config,provider=ProfitableTestProvider())
    service.controls.set(live_approved=True)
    reserve=service.ledger.reserve
    def rollback(request_id,amount):
        reserve(request_id,amount)
        if service.ledger.snapshot()['beta_dispatches']==3:
            service.controls.set(optimization_enabled=False)
    service.ledger.reserve=rollback
    response=asyncio.run(send(service,headers))
    assert response.status_code==200
    assert provider.calls[-1][1]==provider.calls[0][1]
    row=service.journal.records()[0]
    assert row['strategy']=='NO_OP' and row['input_tokens_after']==65000
