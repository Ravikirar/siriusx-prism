"""Adversarial beta controls. All prices/secrets here are TEST DATA."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
import json
from uuid import uuid4

import pytest
from siriusx_beta.config import BetaConfig
from siriusx_beta.controls import Admission, AuthStore, Controls, SpendLedger, ParentLedgerGuard
from siriusx_beta.economics import quote
from siriusx_beta.errors import BetaError, Code
from siriusx_beta.fixtures import CASES
from siriusx_beta.telemetry import MetadataJournal, record


def test_auth_hashed_revocation_allowlist_and_no_secret_storage(tmp_path):
    store = AuthStore(tmp_path/'auth.json')
    client, token = str(uuid4()), 'TEST_DATA_'+'x'*43
    store.enroll(client, token, CASES[:1])
    assert token not in store.path.read_text()
    assert store.authenticate('Bearer '+client+'.'+token) == (client, frozenset(CASES[:1]))
    store.revoke(client)
    with pytest.raises(BetaError, match='BETA_AUTH_REQUIRED'):
        store.authenticate('Bearer '+client+'.'+token)


@pytest.mark.parametrize('token', [None, '', 'secret', 'Bearer not-a-token', '秘密🔐'*30, 'Bearer '+'x'*300])
def test_auth_errors_content_blind(tmp_path, token):
    with pytest.raises(BetaError) as caught:
        AuthStore(tmp_path/'auth.json').authenticate(token)
    assert str(caught.value) == 'BETA_AUTH_REQUIRED'


def test_controls_are_fail_closed_and_rollback_immediate(tmp_path):
    flags = Controls(tmp_path/'controls.json')
    assert not flags.read()['live_approved']
    flags.set(optimization_enabled=False)
    assert not flags.check()['optimization_enabled']
    flags.set(privacy_allowed=False)
    with pytest.raises(BetaError, match='PRIVACY_POLICY_BLOCKED'):
        flags.check()
    flags.path.write_text('{"authorization":"秘密"}',encoding='utf-8')
    with pytest.raises(BetaError, match='PRIVACY_POLICY_BLOCKED'):
        flags.check()


@pytest.mark.parametrize('field,cap', [('maximum_request_cost_usd','0.003'),
    ('maximum_hourly_provider_spend_usd','0.003'),('maximum_daily_provider_spend_usd','0.003'),
    ('maximum_total_provider_spend_usd','0.21214973')])
def test_every_spend_ceiling_refuses_next_dispatch(tmp_path, field, cap):
    cfg = replace(BetaConfig(), **{field:cap})
    ledger = SpendLedger(tmp_path/'spend.db', cfg)
    request = str(uuid4());ledger.admit(request)
    ledger.reserve(request, Decimal('0.003'))
    with pytest.raises(BetaError, match='BETA_SPEND_LIMIT_REACHED'):
        ledger.reserve(request, Decimal('0.000001'))
    assert ledger.snapshot()['beta_dispatches'] == 1
    reopened = SpendLedger(ledger.path,cfg)
    assert reopened.snapshot() == ledger.snapshot()


def test_atomic_concurrent_reservations_cannot_overspend(tmp_path):
    cfg = replace(BetaConfig(), maximum_hourly_provider_spend_usd='0.01')
    ledger = SpendLedger(tmp_path/'spend.db',cfg)
    requests = [str(uuid4()) for _ in range(20)]
    for request in requests: ledger.admit(request)
    def attempt(request):
        try: ledger.reserve(request, Decimal('0.002'));return True
        except BetaError:return False
    with ThreadPoolExecutor(max_workers=10) as executor:
        accepted=list(executor.map(attempt, requests))
    assert sum(accepted)==5
    assert Decimal(ledger.snapshot()['beta_reserved_usd'])==Decimal('0.01')


def test_daily_request_count_and_utc_hour_rollover(tmp_path):
    moment=[0]
    cfg=replace(BetaConfig(),maximum_beta_requests_per_day=1,maximum_hourly_provider_spend_usd='0.002')
    ledger=SpendLedger(tmp_path/'spend.db',cfg,clock=lambda:moment[0])
    request=str(uuid4());ledger.admit(request);ledger.reserve(request,Decimal('0.002'))
    with pytest.raises(BetaError):ledger.admit(str(uuid4()))
    moment[0]=3600;ledger.reserve(request,Decimal('0.002'))
    moment[0]=86400;ledger.admit(str(uuid4()))


def test_parent_ledger_change_refuses_dispatch_without_reset(tmp_path):
    import hashlib
    guard=ParentLedgerGuard.__new__(ParentLedgerGuard)
    guard.path=tmp_path/'parent.json'
    data=json.dumps({'cumulative_attempts':145,'charged_or_reserved_usd':'0.20914973','spending_cap_usd':'1.00'}).encode()
    guard.path.write_bytes(data);guard.pin={'sha256':hashlib.sha256(data).hexdigest()}
    guard.check()
    guard.path.write_bytes(data+b' ')
    with pytest.raises(BetaError,match='BETA_SPEND_LIMIT_REACHED'):guard.check()


def test_capacity_queue_rate_and_cancellation():
    async def run():
        admission=Admission(replace(BetaConfig(),concurrency=1,queue_depth=1))
        first=admission.enter('a');await first.__aenter__()
        task=asyncio.create_task(admission.enter('b').__aenter__())
        await asyncio.sleep(.02)
        with pytest.raises(BetaError, match='BETA_CAPACITY_EXHAUSTED'):
            async with admission.enter('c'):pass
        task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
        await first.__aexit__(None,None,None)
        assert admission.pending==0
        for _ in range(3):
            async with admission.enter('a'):pass
        with pytest.raises(BetaError, match='BETA_RATE_LIMIT_REACHED'):
            async with admission.enter('a'):pass
    asyncio.run(run())


def test_pending_deadline_is_bounded():
    async def run():
        admission=Admission(replace(BetaConfig(),pending_timeout_seconds=1))
        async with admission.enter('a'):
            with pytest.raises(BetaError,match='BETA_CAPACITY_EXHAUSTED'):
                async with admission.enter('b'):pass
        assert admission.pending==0
    asyncio.run(run())


@pytest.mark.parametrize('before,after', [(5000,3000),(20000,12000),(65000,39000)])
def test_cache_loss_and_count_costs_prevent_token_only_selection(before,after):
    value=quote(BetaConfig(),before,after,20)
    assert not value.accepted and Decimal(value.provider_gross_lower_usd)<0
    assert Decimal(value.diagnostic_count_reservations_usd)==Decimal('.002')
    assert Decimal(value.modelled_net_lower_usd)<Decimal(value.provider_gross_lower_usd)
    assert Decimal(value.provider_gross_uncached_scenario_usd)>0


def test_profit_quality_and_latency_gates_independently():
    # TEST DATA cache price equals input price: no discount to destroy.
    cfg=replace(BetaConfig(),cached_input_usd_per_million='0.25')
    assert quote(cfg,65000,30000,20).accepted
    assert not quote(cfg,65000,30000,501).accepted
    assert not quote(cfg,65000,30000,20,quality='UNKNOWN').accepted
    assert not quote(replace(cfg,latency_penalty_usd_per_second='1'),65000,30000,20).accepted


@pytest.mark.parametrize('bad', [{'prompt':'秘密'}, {'nested':{'authorization':'key'}}, {'messages':['sensitive']},
    {'api_key':'key'},{'embedding':[1,2]}, {'response_body':'payload'}])
def test_metadata_rejects_unknown_and_nested_fields(tmp_path,bad):
    row=record(str(uuid4()),str(uuid4()),strategy='STOP',status='BLOCKED',fallback_action='STOP')
    with pytest.raises(ValueError,match='BETA_TELEMETRY_REJECTED'):
        MetadataJournal(tmp_path/'metadata.jsonl').write({**row,**bad})
    assert not (tmp_path/'metadata.jsonl').exists()


@pytest.mark.parametrize('field', ['model','client_id','reason_code','provider_cost_before','quality_status'])
def test_metadata_known_fields_cannot_be_used_to_smuggle_unicode_secret(tmp_path,field):
    row=record(str(uuid4()),str(uuid4()),strategy='STOP',status='FAILED',fallback_action='STOP')
    row[field]='秘密_gुप्त🔐'
    with pytest.raises(ValueError) as caught:MetadataJournal(tmp_path/'metadata.jsonl').write(row)
    assert str(caught.value)=='BETA_TELEMETRY_REJECTED'


def test_thousands_of_metadata_writes(tmp_path):
    journal=MetadataJournal(tmp_path/'metadata.jsonl')
    for _ in range(2000):journal.write(record(str(uuid4()),str(uuid4()),strategy='STOP',status='BLOCKED',fallback_action='STOP'))
    assert len(journal.records())==2000
    assert 'prompt' not in journal.path.read_text()
