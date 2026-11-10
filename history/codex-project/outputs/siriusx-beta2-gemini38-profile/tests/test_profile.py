"""TEST DATA counts and mock providers cannot calibrate a live profile."""
import asyncio
from dataclasses import asdict, replace
from decimal import Decimal
import json

import httpx
import pytest

import calibration as c
import cohort
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f
from siriusx_beta2.cache_applicability import CacheState, GEMINI_RULES, classify_cache, CacheRequestMetadata
from siriusx_beta2.config import BetaConfig
from siriusx_optimizer.enums import PrivacyStatus, Strategy
from siriusx_optimizer.gateway.security import GatewayError


def evidence(native, count):
    return c.receipt(native, count, 'TEST_DATA')


@pytest.mark.parametrize('count', [4094, 4095, 4096, 4097, 4098])
def test_documented_exact_boundary(count):
    native = cohort.native(cohort.request())
    receipt = evidence(native, count)
    classified = profile.classify(native, receipt)
    assert classified.cache_state is (CacheState.CACHE_INELIGIBLE if count < 4096 else CacheState.UNKNOWN)
    assert not classified.live_evidence
    if count >= 4096:
        assert profile.preflight(native, receipt, 2000, 100)['strategy'] == Strategy.NO_OP.value
    else:
        assert profile.reason(classified) == 'BELOW_DOCUMENTED_CACHE_MINIMUM'


@pytest.mark.parametrize('key', ['cachedContent', 'cached_content', 'previous_interaction_id', 'session', 'thoughtSignature'])
@pytest.mark.parametrize('nested', [False, True])
def test_explicit_or_stateful_reference_fails_conservatively(key, nested):
    native = cohort.native(cohort.request())
    native['extensions' if nested else key] = {key: 'TEST_DATA_REF'} if nested else 'TEST_DATA_REF'
    assert profile.classify(native, evidence(native, 3250)).cache_state is CacheState.UNKNOWN


@pytest.mark.parametrize('bad', [None, {}, {'tokens': 3250}, 'TEST_SECRET_秘密'])
def test_missing_capability_count_proof_never_ineligible(bad):
    native = cohort.native(cohort.request())
    assert profile.classify(native, bad).cache_state is CacheState.UNKNOWN


@pytest.mark.parametrize('bad', [True, 0, -1, '3250', float('nan')])
def test_malformed_usage_never_ineligible(bad):
    native = cohort.native(cohort.request())
    proof = evidence(native, 3250)
    proof['tokens'] = bad
    assert profile.classify(native, proof).cache_state is CacheState.UNKNOWN


def test_exact_model_registry_and_old_profile_unchanged():
    registered = profile.registry().get('GEMINI', profile.MODEL)
    assert registered.capabilities.cache_minimum_tokens == 4096
    assert registered.capabilities.supports_tools and registered.capabilities.supports_streaming
    assert registered.pricing.input_cost_per_million == Decimal('.75')
    assert registered.pricing.output_cost_per_million == Decimal('3.75')
    with pytest.raises(KeyError):
        profile.registry().get('GEMINI', 'gemini-3.1-flash-lite')
    original = CacheRequestMetadata(GEMINI_RULES.provider, GEMINI_RULES.model, GEMINI_RULES.service,
        input_tokens=3000, exact_input_count=True, explicit_cache_attached=False)
    assert classify_cache(original, GEMINI_RULES).cache_state is CacheState.UNKNOWN


def test_wrong_model_or_changed_counted_body_refused():
    native = cohort.native(cohort.request())
    proof = evidence(native, 3250)
    assert profile.classify(native, proof, model='gemini-3.1-flash-lite').cache_state is CacheState.UNKNOWN
    native['generationConfig']['temperature'] = 1
    assert profile.classify(native, proof).cache_state is CacheState.UNKNOWN


def test_all_existing_floors_and_caps_preserved():
    old, new = asdict(BetaConfig()), asdict(profile.LIMITS)
    for name in ('input_usd_per_million', 'cached_input_usd_per_million', 'output_usd_per_million'):
        old.pop(name)
        new.pop(name)
    assert old == new
    assert profile.POLICY.max_added_latency_ms == 500


@pytest.mark.parametrize('ratio', [20, 30, 40])
def test_closed_cohort_full_integrity_and_economic_rejection(ratio):
    original = cohort.request(ratio)
    estimated = cohort.estimated_tokens(original)
    assert 3000 <= estimated <= 3500  # Heuristic only, never the live gate.
    ctx = cohort.context(original, 3250, 3250*(100-ratio)//100)
    optimized, checked = cohort.integrity(original, ctx)
    assert checked.status.value == 'PASS'
    assert ctx.decision.selected_strategy is Strategy.NO_OP
    assert optimized['messages'] == original['messages']
    assert optimized['tools'] == original['tools']
    assert optimized['response_format'] == original['response_format']
    assert len(optimized['retrieved_documents']) < len(original['retrieved_documents'])
    native = cohort.native(original)
    result = profile.preflight(native, evidence(native, 3250), 3250*(100-ratio)//100, 100)
    assert result['strategy'] == Strategy.NO_OP.value
    assert Decimal(result['modelled_net_lower_usd']) < 0
    assert Decimal(result['diagnostic_count_reservations_usd']) == Decimal('.002')


def test_every_requested_size_density_below_unchanged_minimum():
    for count in range(3000, 3501):
        for ratio in (20, 30, 40):
            removed = count*ratio//100
            assert removed < profile.LIMITS.minimum_duplicate_tokens
            # Even optimistic input-only savings cannot cover the two retained
            # count reservations; output/execution/latency only worsen this.
            assert Decimal(removed)*Decimal('.75')/1000000 < Decimal('.002')


@pytest.mark.parametrize('privacy,allowed,capacity', [(False, True, True), (True, False, True), (True, True, False)])
def test_preflight_security_and_capacity_gate(privacy, allowed, capacity):
    native = cohort.native(cohort.request())
    result = profile.preflight(native, evidence(native, 3250), 2000, 100,
        privacy=privacy, route_allowed=allowed, capacity_ready=capacity)
    assert not result['eligible']
    assert result['strategy'] == (Strategy.STOP.value if not privacy or not allowed else Strategy.NO_OP.value)


@pytest.mark.parametrize('privacy,allowed', [(PrivacyStatus.BLOCKED, True), (PrivacyStatus.ALLOWED, False)])
def test_frozen_pipeline_privacy_stop(privacy, allowed):
    pipe = profile.pipeline(privacy=privacy, route_allowed=allowed)
    chat = f.render(cohort.request())
    try:
        with pytest.raises(GatewayError):
            pipe.prepare(chat, p.encode(chat))
    finally:
        pipe.shutdown_plugins()


@pytest.mark.parametrize('fault', ['number', 'date', 'negation', 'unicode', 'schema'])
def test_corrupted_projection_never_passes_integrity(fault):
    original = cohort.request()
    ctx = cohort.context(original, 3250, 2200)
    optimized = f.distinct(original)
    if fault == 'schema':
        optimized['response_format']['json_schema']['schema']['properties']['quantity']['type'] = 'string'
    else:
        before, after = {'number': ('50', '500'), 'date': ('2026-09-27', '2026-09-28'),
                         'negation': ('never', 'always'), 'unicode': ('नमस्ते🌍', 'hello')}[fault]
        optimized['retrieved_documents'][0]['content'] = optimized['retrieved_documents'][0]['content'].replace(before, after)
    with pytest.raises(Exception):
        f.integrity(original, optimized, ctx)


class Ledger:
    def __init__(self):
        self.admissions, self.reservations = [], []
    def admit(self, request_id):
        self.admissions.append(request_id)
    def reserve(self, request_id, reserve):
        assert request_id in self.admissions and reserve < Decimal('.02')
        self.reservations.append((request_id, reserve))


class Fragmented(httpx.AsyncByteStream):
    def __init__(self, value):
        self.value = value
    async def __aiter__(self):
        for byte in self.value:
            yield bytes([byte])


def mock_provider(seen, fault=None):
    def handle(request):
        seen.append((request.url.path, request.content))
        if len(seen) == 1:
            if fault == 'timeout':
                raise httpx.ReadTimeout('TEST_SECRET_秘密', request=request)
            if fault == 'http':
                return httpx.Response(403, json={'error': 'TEST_SECRET_秘密'})
        if request.url.path.endswith(':countTokens'):
            return httpx.Response(200, json={'totalTokens': 4096 if fault == 'threshold' else 3250})
        usage = dict(promptTokenCount=3251 if fault == 'accounting' else 3250,
                     candidatesTokenCount=40, totalTokenCount=3290)
        text = json.dumps(f.EXPECTED, ensure_ascii=False) if fault != 'quality' else 'TEST_SECRET_秘密'
        response = dict(modelVersion=profile.MODEL, usageMetadata=usage,
            candidates=[dict(index=0, finishReason='STOP', content=dict(role='model', parts=[dict(text=text)]))])
        if ':streamGenerateContent' in request.url.path:
            return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                stream=Fragmented(b'data: '+p.encode(response)+b'\r\n\r\n'))
        return httpx.Response(200, json=response)
    return httpx.MockTransport(handle)


def test_exact_minimal_calibration_sequence_and_streaming(monkeypatch, tmp_path):
    monkeypatch.setattr(c, 'guard', lambda: None)
    seen, ledger = [], Ledger()
    state = asyncio.run(c.collect('TEST_DATA_KEY', ledger, tmp_path,
        transport=mock_provider(seen), pause=0, source='TEST_DATA'))
    assert state['stage'] == 'CALIBRATION_PASSED'
    assert len(seen) == len(ledger.reservations) == 18
    assert [(r['route'], r['stream']) for r in state['records']] == c.OPERATIONS
    assert len({body for path, body in seen if not path.endswith(':countTokens')}) == 1
    assert all(r['source'] == 'TEST_DATA' for r in state['records'])
    assert 'TEST_DATA_KEY' not in (tmp_path/'state.json').read_text()
    assert len({r['model'] for r in state['records']}) == 1


@pytest.mark.parametrize('fault,maximum_calls', [('timeout', 1), ('http', 1), ('threshold', 1), ('accounting', 2), ('quality', 2)])
def test_failure_stops_without_retry_or_payload_logging(monkeypatch, tmp_path, caplog, fault, maximum_calls):
    monkeypatch.setattr(c, 'guard', lambda: None)
    seen, ledger = [], Ledger()
    state = asyncio.run(c.collect('TEST_SECRET_KEY', ledger, tmp_path,
        transport=mock_provider(seen, fault), pause=0, source='TEST_DATA'))
    assert state['stage'] == 'STOPPED'
    assert len(seen) == maximum_calls
    assert len(ledger.reservations) == maximum_calls
    assert 'TEST_SECRET' not in (tmp_path/'state.json').read_text()
    assert 'TEST_SECRET' not in caplog.text


@pytest.mark.parametrize('reserved,accepted', [('.01', True), ('.099', False)])
def test_shared_campaign_caps_cannot_be_increased(tmp_path, reserved, accepted):
    from siriusx_beta2.controls import SpendLedger
    from uuid import uuid4
    ledger = SpendLedger(tmp_path/'spend.sqlite3', profile.LIMITS)
    # Actual shared cap code; split reservations obey the per-request limit.
    remaining = Decimal(reserved)
    while remaining:
        request_id = str(uuid4())
        ledger.admit(request_id)
        amount = min(remaining, Decimal('.02'))
        ledger.reserve(request_id, amount)
        remaining -= amount
    if accepted:
        c.admit_campaign(ledger, Decimal('.05392125'))
    else:
        with pytest.raises(c.Stop, match='SPENDING_OR_DAILY_ADMISSION_CAP'):
            c.admit_campaign(ledger, Decimal('.05392125'))


@pytest.mark.parametrize('ratio', [20, 30, 40])
def test_smaller_unexecuted_draft_retains_integrity_without_claiming_live_counts(ratio):
    import safe_cohort
    original = safe_cohort.request(ratio)
    assert len(original['retrieved_documents']) == 28
    distinct = f.distinct(original)
    assert len(distinct['retrieved_documents']) == 28-28*ratio//100
    before, after = cohort.estimated_tokens(original), cohort.estimated_tokens(distinct)
    ctx = cohort.context(original, before, after)
    assert ctx.decision.selected_strategy is Strategy.NO_OP
    assert cohort.integrity(original, ctx)[1].status.value == 'PASS'
    assert original['messages'] == cohort.request(ratio)['messages']
    assert 'countTokens' not in original
