"""All receipt counts, keys and provider responses in this file are TEST DATA."""
import asyncio
from dataclasses import asdict
from decimal import Decimal
import json
import warnings

import httpx
import pytest

import count_only as c
import high_duplicate_cohort as h
import economics_correction as e
import prism_gemini38_profile as profile
from accounting import NativeSpendLedger
from siriusx_beta2 import fixtures as f
from siriusx_beta2.protocol import Stop


def pair(nominal=75, before=3200, after=1100):
    original = h.request(nominal)
    transformed, _ = h.transform(original)
    bodies = h.native(original), h.native(transformed)
    return (*bodies, c.record_receipt(bodies[0], before, 'TEST_DATA'),
            c.record_receipt(bodies[1], after, 'TEST_DATA'))


@pytest.mark.parametrize('nominal', h.RATIOS)
def test_exact_dedupe_preserves_all_unique_facts_and_invariant_fields(nominal):
    original = h.request(nominal)
    before = json.dumps(original, sort_keys=True, ensure_ascii=False)
    transformed, checks = h.transform(original)
    assert json.dumps(original, sort_keys=True, ensure_ascii=False) == before
    assert checks['quality'] == 'PASS'
    assert transformed == f.distinct(original)
    assert {json.dumps(doc, sort_keys=True) for doc in original['retrieved_documents']} == {
        json.dumps(doc, sort_keys=True) for doc in transformed['retrieved_documents']}
    for key in ('messages', 'tools', 'response_format'):
        assert original[key] == transformed[key]
    assert h.context(original).policy.max_added_latency_ms == 500
    assert e.LIMITS.minimum_duplicate_tokens == 2000


@pytest.mark.parametrize('before', [3150, 3300, 3301, 4095, 4096, 4097])
def test_exact_count_ceiling_and_cache_threshold(before):
    result = c.qualify(*pair(before=before, after=before-2100))
    assert result['cache_state'] == ('CACHE_INELIGIBLE' if before <= 3300 else 'UNKNOWN')
    assert result['eligible'] is (before <= 3300)
    if before > 3300:
        assert result['strategy'] == 'NO_OP'


@pytest.mark.parametrize('removed', [1999, 2000, 2001])
def test_unchanged_provider_measured_duplicate_floor(removed):
    result = c.qualify(*pair(after=3200-removed))
    assert result['actual_tokens_removed'] == removed
    assert result['eligible'] is (removed >= 2000)
    assert not result['provider_measured']


@pytest.mark.parametrize('ms,quality,eligible', [(500, 'PASS', True), (501, 'PASS', False),
    (100, 'UNKNOWN', False), (100, 'FAIL', False)])
def test_latency_and_quality_floors(ms, quality, eligible):
    result = c.qualify(*pair(), added_ms=ms, quality=quality)
    assert result['eligible'] is eligible


@pytest.mark.parametrize('representation', ['original', 'transformed'])
@pytest.mark.parametrize('field', ['model', 'source', 'body_sha256', 'tokens'])
def test_both_receipts_are_bound_to_native_bodies_and_model(representation, field):
    args = list(pair()); evidence = args[2 if representation == 'original' else 3]
    evidence[field] = {'model': 'wrong-model', 'source': 'HEURISTIC', 'body_sha256': '0'*64, 'tokens': True}[field]
    result = c.qualify(*args)
    assert not result['eligible'] and result['strategy'] == 'NO_OP'


@pytest.mark.parametrize('key', ['cachedContent', 'cached_content', 'session', 'thoughtSignature'])
@pytest.mark.parametrize('representation', [0, 1])
def test_explicit_cache_references_rejected(key, representation):
    args = list(pair())
    args[representation]['extension'] = {key: 'TEST_DATA_REFERENCE'}
    args[representation+2] = c.record_receipt(args[representation], 3200 if representation == 0 else 1100, 'TEST_DATA')
    result = c.qualify(*args)
    assert not result['eligible'] and result['cache_state'] == 'UNKNOWN'


@pytest.mark.parametrize('privacy,allowed', [(False, True), (True, False)])
def test_privacy_stop_before_receipt_or_economics(privacy, allowed):
    result = c.qualify(None, None, None, None, privacy=privacy, route_allowed=allowed)
    assert result['strategy'] == 'STOP'


@pytest.mark.parametrize('failure', ['numeric', 'date', 'negation', 'unique_fact', 'unicode', 'schema', 'tool'])
def test_integrity_rejects_protected_changes(failure):
    original = h.request(75); transformed = f.distinct(original)
    if failure == 'schema':
        transformed['response_format'] = {}
    elif failure == 'tool':
        transformed['tools'] = []
    else:
        before, after = {'numeric': ('50', '500'), 'date': ('2026-09-27', '2026-09-28'),
            'negation': ('Never', 'Always'), 'unique_fact': ('120', '121'), 'unicode': ('नमस्ते🌍', '')}[failure]
        transformed['retrieved_documents'][0]['content'] = transformed['retrieved_documents'][0]['content'].replace(before, after)
    with pytest.raises((ValueError, Stop)):
        f.integrity(original, transformed, h.context(original))


def test_economic_terms_keep_all_legitimate_costs():
    result = c.qualify(*pair(after=1200))
    assert Decimal(result['provider_gross_saving_usd']) == Decimal('.0015')
    assert Decimal(result['execution_usd']) == Decimal('.0000033')
    assert Decimal(result['latency_penalty_usd']) == Decimal('.0001')
    assert Decimal(result['modelled_net_usd']) == Decimal('.0013967')
    assert result['baseline_output_reservation_usd'] == result['optimized_output_reservation_usd'] == '.00192'.replace('.', '0.', 1)
    old, new = asdict(profile.LIMITS), asdict(e.LIMITS)
    assert {k for k in old if old[k] != new[k]} == {'count_reservation_usd'}


def configure(monkeypatch, tmp_path):
    (tmp_path/'run').mkdir()
    monkeypatch.setattr(c, 'HERE', tmp_path)
    monkeypatch.setattr(c.calibration, 'guard', lambda: None)
    return NativeSpendLedger(tmp_path/'spend.sqlite3', e.LIMITS)


def fake_count(request):
    assert request.url.path.endswith(':countTokens')
    assert ':generateContent' not in str(request.url)
    body = json.loads(request.content)['generateContentRequest']
    assert body['model'] == 'models/gemini-3.8-flash'
    text = body['contents'][-1]['parts'][0]['text']
    units = [line for line in text.splitlines() if line.startswith('Source ')]
    return httpx.Response(200, json={'totalTokens': 500+100*len(units)})


def test_count_only_density_adjustment_zero_dollars_and_no_generation(monkeypatch, tmp_path, caplog):
    ledger = configure(monkeypatch, tmp_path)
    seen = []
    def handler(request):
        seen.append(request.url.path)
        return fake_count(request)
    state = asyncio.run(c.collect('TEST_DATA_ASCII_KEY', ledger,
        transport=httpx.MockTransport(handler), pause=0))
    assert state['stage'] == 'PREFLIGHT_NOT_READY'  # TEST DATA never qualifies LIVE
    assert state['generation_calls'] == 0 and len(seen) == 10
    finals = {row['nominal_duplicate_percent']: row for row in state['cases']}
    assert all(row['eligible'] and row['actual_tokens_removed'] >= 2000 for row in finals.values())
    assert Decimal(ledger.snapshot()['beta_reserved_usd']) == 0
    assert ledger.snapshot()['beta_dispatches'] == 10
    serialized = ''.join(path.read_text() for path in (tmp_path/'run').glob('*.json'))
    assert 'TEST_DATA_ASCII_KEY' not in serialized+caplog.text
    assert all(path.endswith(':countTokens') for path in seen)


@pytest.mark.parametrize('failure', ['http', 'malformed', 'timeout', 'cache', 'too_large'])
def test_failed_counts_stop_without_retry_or_secret_leak(monkeypatch, tmp_path, caplog, failure):
    ledger = configure(monkeypatch, tmp_path)
    seen = []
    def handler(request):
        seen.append(request.url.path)
        if failure == 'http':
            return httpx.Response(403, text='TEST_DATA_SENSITIVE_PROVIDER_RESPONSE_秘密')
        if failure == 'timeout':
            raise httpx.ReadTimeout('TEST_DATA_ASCII_KEY')
        if failure == 'malformed':
            return httpx.Response(200, text='TEST_DATA_SENSITIVE_PROVIDER_RESPONSE_秘密')
        if failure == 'cache':
            return httpx.Response(200, json={'totalTokens': 3200, 'cachedContentTokenCount': 1})
        return httpx.Response(200, json={'totalTokens': 4096 if len(seen)%2 else 1200})
    state = asyncio.run(c.collect('TEST_DATA_ASCII_KEY', ledger,
        transport=httpx.MockTransport(handler), pause=0))
    if failure == 'too_large':
        assert state['stage'] == 'PREFLIGHT_NOT_READY'
        assert all(not row['eligible'] and row['cache_state'] == 'UNKNOWN' for row in state['cases'])
    else:
        assert state['stage'] == 'STOPPED' and len(seen) == 1
    serialized = ''.join(path.read_text() for path in (tmp_path/'run').glob('*.json'))
    assert 'TEST_DATA_ASCII_KEY' not in serialized+caplog.text
    assert 'TEST_DATA_SENSITIVE_PROVIDER_RESPONSE_秘密' not in serialized+caplog.text
    assert state['generation_calls'] == 0


def test_guard_failure_prevents_any_provider_call(monkeypatch, tmp_path):
    ledger = configure(monkeypatch, tmp_path)
    def blocked():
        raise c.Stop('PRIVACY_POLICY_BLOCKED')
    monkeypatch.setattr(c.calibration, 'guard', blocked)
    seen = []
    state = asyncio.run(c.collect('TEST_DATA_KEY', ledger,
        transport=httpx.MockTransport(lambda request: seen.append(request)), pause=0))
    assert state['stage'] == 'STOPPED' and state['stop_reason'] == 'PRIVACY_POLICY_BLOCKED'
    assert seen == [] and ledger.snapshot()['beta_dispatches'] == 0


def test_hidden_key_prompt_refuses_echo_fallback(monkeypatch):
    monkeypatch.setattr(c.sys.stdin, 'isatty', lambda: True)
    def fallback(prompt):
        warnings.warn('Cannot control echo on the terminal', c.getpass.GetPassWarning)
        raise AssertionError('Echoed input must never be read')
    monkeypatch.setattr(c.getpass, 'getpass', fallback)
    with pytest.raises(c.getpass.GetPassWarning):
        c.read_hidden_key()


def test_hidden_key_prompt_requires_interactive_terminal(monkeypatch):
    monkeypatch.setattr(c.sys.stdin, 'isatty', lambda: False)
    with pytest.raises(c.Stop, match='HIDDEN_INTERACTIVE_TERMINAL_REQUIRED'):
        c.read_hidden_key()
