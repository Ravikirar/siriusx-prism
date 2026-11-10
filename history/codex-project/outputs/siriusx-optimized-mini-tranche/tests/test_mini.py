import asyncio
from decimal import Decimal
import json
from pathlib import Path
from time import perf_counter

import httpx
import pytest
from accounting import NativeSpendLedger
import calibration
import count_only
import economics_correction as e
import high_duplicate_cohort as h
import mini_metadata
import mini_policy as policy
import mini_run as run
import mini_worker
import native_protocol as p
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.plugins import PluginSpec
from siriusx_optimizer.plugins.models import PluginOutcome

KEY = 'TEST_ONLY_KEY_abcdef'


class Supervisor:
    def __init__(self, ready=True):
        self.available, self.calls = ready, 0
    def ready(self): return self.available
    def stats(self): return {'started': self.calls, 'idle_worker_pids': ()}
    def call(self, spec, job, **kwargs):
        self.calls += 1
        return PluginOutcome(success=True, value=mini_worker.transform(job))


class Pieces(httpx.AsyncByteStream):
    def __init__(self, payload): self.payload = payload
    async def __aiter__(self):
        for i in range(0, len(self.payload), 7): yield self.payload[i:i+7]


def tokens(body):
    units = body['contents'][-1]['parts'][0]['text'].count('Source SYNTHETIC_')
    return {28: 3235, 8: 1095, 7: 988}[units]


def generation(body, *, quantity=50, offset=0, cached=None, output=40):
    result = dict(f.EXPECTED); result['quantity'] = quantity
    text = json.dumps(result, ensure_ascii=False)
    prompt = tokens(body)+offset
    usage = dict(promptTokenCount=prompt, candidatesTokenCount=output, totalTokenCount=prompt+output)
    if cached is not None: usage['cachedContentTokenCount'] = cached
    first = dict(modelVersion=p.MODEL, candidates=[{'content': {'parts': [{'text': text[:25]}]}}])
    last = dict(modelVersion=p.MODEL, candidates=[{'content': {'parts': [{'text': text[25:]}]}, 'finishReason': 'STOP'}], usageMetadata=usage)
    return b''.join(b'data: '+p.encode(value)+b'\n\n' for value in (first, last))


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path/'run').mkdir()
    monkeypatch.setattr(run, 'HERE', tmp_path)
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    return tmp_path, NativeSpendLedger(tmp_path/'spend.sqlite3', e.LIMITS)


def handler(request):
    body = json.loads(request.content)
    if request.url.path.endswith(':countTokens'):
        return httpx.Response(200, json={'totalTokens': tokens(body['generateContentRequest'])})
    return httpx.Response(200, stream=Pieces(generation(body)), headers={'x-request-id': 'synthetic-request'})


def test_complete_six_generation_mock_never_claims_live(sandbox):
    folder, ledger = sandbox
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(handler), pause=0))
    assert state['stage'] == 'NOT_PASSED' and state['source'] == 'TEST_DATA'
    assert state['generation_calls_attempted'] == state['generation_calls_completed'] == 6
    assert len(state['pairs']) == 3
    assert all(row['completed'] and row['optimized']['strategy'] == 'DEDUPLICATE' for row in state['pairs'])
    assert [row['optimized']['actual_tokens_removed'] for row in state['pairs']] == [2247, 2140, 2247]
    assert all(row['economics']['accepted'] and Decimal(row['economics']['modelled_net_usd']) > 0 for row in state['pairs'])
    persisted = ''.join(path.read_text() for path in (folder/'run').glob('*.json'))
    assert KEY not in persisted and 'नमस्ते' not in persisted and 'Atlas' not in persisted
    assert ledger.snapshot()['beta_dispatches'] == 12
    assert Decimal(ledger.snapshot()['lifetime_reserved_usd']) <= 1


@pytest.mark.parametrize('fault', ['http', 'timeout', 'usage', 'quality', 'cache', 'key_header', 'cancel'])
def test_generation_failure_stops_without_retry(sandbox, fault):
    folder, ledger = sandbox
    seen = []
    def failing(request):
        seen.append(request.url.path)
        if request.url.path.endswith(':countTokens'): return handler(request)
        if fault == 'http': return httpx.Response(403, text=KEY+'秘密')
        if fault == 'timeout': raise httpx.ReadTimeout(KEY)
        if fault == 'cancel': raise asyncio.CancelledError()
        body = json.loads(request.content)
        payload = generation(body, quantity=500 if fault == 'quality' else 50,
            offset=1 if fault == 'usage' else 0, cached=1 if fault == 'cache' else None)
        return httpx.Response(200, stream=Pieces(payload), headers={'x-request-id': KEY if fault == 'key_header' else 'synthetic'})
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(failing), pause=0))
    assert state['stage'] == 'STOPPED' and len(seen) == 3
    assert state['generation_calls_attempted'] == 1 and state['generation_calls_completed'] == 0
    assert KEY not in ''.join(path.read_text() for path in (folder/'run').glob('*.json'))


@pytest.mark.parametrize('count', [3301, 4095, 4096, 5000])
def test_original_margin_blocks_generation(sandbox, count):
    _, ledger = sandbox
    def response(request):
        assert request.url.path.endswith(':countTokens')
        return httpx.Response(200, json={'totalTokens': count})
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(response), pause=0))
    assert state['generation_calls_attempted'] == 0
    assert len(state['admissions']) == 3 and all(not row['accepted'] for row in state['admissions'])


def test_no_ready_worker_uses_noop_not_forced_dedupe(sandbox):
    _, ledger = sandbox
    supervisor = Supervisor(False)
    state = asyncio.run(run.collect(KEY, ledger, supervisor, transport=httpx.MockTransport(handler), pause=0))
    assert supervisor.calls == 0
    assert all(row['optimized']['strategy'] == 'NO_OP' and row['optimized']['actual_tokens_removed'] == 0 for row in state['pairs'])
    assert state['stage'] == 'NOT_PASSED'


def test_privacy_block_prevents_every_request(sandbox, monkeypatch):
    _, ledger = sandbox
    def blocked(): raise calibration.Stop('PRIVACY_POLICY_BLOCKED')
    monkeypatch.setattr(calibration, 'guard', blocked)
    def forbidden(request): pytest.fail('provider dispatch after privacy block')
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(forbidden), pause=0))
    assert state['stage'] == 'STOPPED' and state['provider_operations'] == 0


@pytest.mark.parametrize('case', [65, 70, 75])
def test_fixed_worker_preserves_all_unique_units(case):
    result = mini_worker.transform({'case': case})
    assert result['quality'] == 'PASS' and result['post_execution_repriced']
    original = mini_worker.original(case)
    kept = [doc for i, doc in enumerate(original['retrieved_documents']) if i not in result['removed_indices']]
    assert kept == f.distinct(original)['retrieved_documents']


@pytest.mark.parametrize('value', [{}, {'case': 60}, {'case': True}, {'case': 65, 'callback': 'x:y'}])
def test_arbitrary_jobs_are_rejected(value):
    with pytest.raises(ValueError): mini_worker.transform(value)


@pytest.mark.parametrize('field', ['prompt', 'messages', 'content', 'authorization', 'api_key', 'embedding', '_before_native'])
def test_nested_raw_metadata_rejected(field):
    with pytest.raises(ValueError, match='^MINI_METADATA_REJECTED$'):
        mini_metadata.validate({'pairs': [{field: KEY+'秘密'}]})


def test_supervisor_never_waits_for_worker_or_accepts_external_callback():
    supervisor = policy.ReadyOnlySupervisor()
    try:
        started = perf_counter()
        assert supervisor._lease_idle(perf_counter()+5, None) is None
        assert perf_counter()-started < .1
        with pytest.raises(ValueError, match='MINI_CALLBACK_FORBIDDEN'):
            supervisor.call(PluginSpec(module='user_module', function='callback'), {})
        assert not supervisor.stats()['spawned']
    finally: supervisor.close()


def test_budget_cap_is_not_increased(sandbox):
    _, ledger = sandbox
    assert run.campaign_budget(ledger) == Decimal('.026370')
    assert e.LIMITS.maximum_added_latency_ms == 500
    assert e.LIMITS.minimum_duplicate_tokens == 2000
    assert e.LIMITS.maximum_total_provider_spend_usd == '1.00'


def test_over_500_ms_never_dispatches_transformed(sandbox):
    folder, ledger = sandbox
    from uuid import uuid4
    native = h.native(mini_worker.original(70)); ident = str(uuid4()); ledger.admit(ident)
    def forbidden(request): pytest.fail('late optimized dispatch')
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(forbidden)) as client:
            with pytest.raises(calibration.Stop, match='LATENCY_GATE_FAIL'):
                await run.observe(client, ledger, ident, native, KEY, [], pair='B', route='SIRIUSX',
                    expected=3235, source='TEST_DATA', opt_started=perf_counter()-1, preparation={})
    asyncio.run(scenario())
    operations = json.loads((folder/'run/operations.json').read_text())
    assert operations[0]['attempted'] is False and operations[0]['error'] == 'LATENCY_GATE_FAIL'


def test_spend_failure_never_calls_provider(sandbox, monkeypatch):
    _, ledger = sandbox
    from uuid import uuid4
    ident = str(uuid4()); ledger.admit(ident)
    def blocked(*args): raise calibration.Stop('BETA_SPEND_LIMIT_REACHED')
    monkeypatch.setattr(ledger, 'reserve_native', blocked)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: pytest.fail('unreserved dispatch'))) as client:
            with pytest.raises(calibration.Stop, match='BETA_SPEND_LIMIT_REACHED'):
                await run.observe(client, ledger, ident, h.native(mini_worker.original(70)), KEY, [],
                    pair='B', route='DIRECT', expected=3235, source='TEST_DATA')
    asyncio.run(scenario())


def test_current_privacy_rechecked_after_reservation(sandbox, monkeypatch):
    folder, ledger = sandbox
    from uuid import uuid4
    ident = str(uuid4()); ledger.admit(ident)
    calls = []
    def current():
        calls.append(True)
        if len(calls) == 2: raise calibration.Stop('PRIVACY_POLICY_BLOCKED')
    monkeypatch.setattr(run, 'guard', current)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: pytest.fail('privacy bypass'))) as client:
            with pytest.raises(calibration.Stop, match='PRIVACY_POLICY_BLOCKED'):
                await run.observe(client, ledger, ident, h.native(mini_worker.original(70)), KEY, [],
                    pair='B', route='DIRECT', expected=3235, source='TEST_DATA')
    asyncio.run(scenario())
    assert not json.loads((folder/'run/operations.json').read_text())[0]['attempted']


def test_quality_failure_withholds_transformed_request(sandbox):
    _, ledger = sandbox
    class Corrupted(Supervisor):
        def call(self, *args, **kwargs): return PluginOutcome(success=True, value={'quality': 'FAIL'})
    state = asyncio.run(run.collect(KEY, ledger, Corrupted(), transport=httpx.MockTransport(handler), pause=0))
    assert state['stop_reason'] == 'QUALITY_INTEGRITY_FAIL'
    assert state['generation_calls_attempted'] == 1
    assert not state['pairs'][0]['optimized']['dispatched']


def test_output_variation_cannot_change_input_gross_saving(sandbox):
    _, ledger = sandbox
    def variable(request):
        if request.url.path.endswith(':countTokens'): return handler(request)
        body = json.loads(request.content)
        return httpx.Response(200, stream=Pieces(generation(body, output=100 if tokens(body)==3235 else 10)))
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(variable), pause=0))
    assert [row['economics']['provider_gross_saving_usd'] for row in state['pairs']] == ['0.00168525', '0.00160500', '0.00168525']
    assert all(row['economics']['output_cost_direct_usd'] != row['economics']['output_cost_optimized_usd'] for row in state['pairs'])


def test_opaque_id_retained_on_provider_error_without_body(sandbox):
    folder, ledger = sandbox
    def response(request):
        if request.url.path.endswith(':countTokens'): return handler(request)
        return httpx.Response(503, text=KEY+'秘密', headers={'x-request-id': 'opaque-synthetic-123'})
    state = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=httpx.MockTransport(response), pause=0))
    assert state['stage'] == 'STOPPED' and state['generation_calls_attempted'] == 1
    operations = json.loads((folder/'run/operations.json').read_text())
    assert operations[-1]['provider_request_id'] == 'opaque-synthetic-123'
    assert KEY not in (folder/'run/operations.json').read_text()
