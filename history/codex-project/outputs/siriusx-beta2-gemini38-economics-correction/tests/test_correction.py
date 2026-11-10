"""Offline tests only. All counts/keys/HTTP failures here are TEST DATA."""
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
import json
from uuid import uuid4

import pytest

import accounting as a
import cohort
import corrected_cohort as c
import economics_correction as e
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f
from siriusx_beta2.cache_applicability import CacheState
from siriusx_beta2.errors import BetaError
from siriusx_optimizer.enums import PrivacyStatus
from siriusx_optimizer.gateway.security import GatewayError


def receipt(native, count):
    return dict(model=profile.MODEL, tokens=count, body_sha256=sha256(p.encode(native)).hexdigest(), source='TEST_DATA')


@pytest.mark.parametrize('suffix,operation', [(':countTokens', a.Operation.COUNT),
    (':generateContent', a.Operation.GENERATION), (':streamGenerateContent?alt=sse', a.Operation.GENERATION)])
def test_exact_native_operation(suffix, operation):
    assert a.classify(profile.BASE+suffix) is operation


@pytest.mark.parametrize('endpoint', ['https://example.test/countTokens',
    profile.BASE+':countTokens?key=TEST_DATA_SECRET', profile.BASE+':GetTokens',
    profile.BASE+':generateContent?key=TEST_DATA_SECRET', 'https://aiplatform.googleapis.com/countTokens'])
def test_other_service_and_secret_query_not_given_free_treatment(endpoint):
    assert a.classify(endpoint) is a.Operation.OTHER
    with pytest.raises(BetaError) as error:
        a.reservation(endpoint, 3200)
    assert 'TEST_DATA_SECRET' not in str(error.value)


@pytest.mark.parametrize('status', [None, 200, 400, 401, 403, 429, 500, 503])
def test_failed_count_has_no_provider_inference_cost(status):
    endpoint = profile.BASE+':countTokens'
    assert a.reservation(endpoint, 3200) == 0
    assert a.retained_after_failure(endpoint, Decimal('.001'), status) == 0


@pytest.mark.parametrize('suffix', [':generateContent', ':streamGenerateContent?alt=sse'])
@pytest.mark.parametrize('status', [None, 200, 400, 403, 429, 500, 503, '400', True])
def test_failed_generation_keeps_full_hold_except_documented_statuses(suffix, status):
    endpoint = profile.BASE+suffix
    reserved = a.reservation(endpoint, 3300)
    assert reserved == Decimal('.004395')
    expected = Decimal(0) if type(status) is int and status in (400, 500) else reserved
    assert a.retained_after_failure(endpoint, reserved, status) == expected


def test_free_counts_consume_admissions_and_dispatch_attempts(tmp_path):
    ledger = a.NativeSpendLedger(tmp_path/'spend.sqlite3', e.LIMITS)
    ident = str(uuid4())
    with pytest.raises(BetaError):
        ledger.reserve_native(ident, profile.BASE+':countTokens', 3200)
    ledger.admit(ident)
    ledger.reserve_native(ident, profile.BASE+':countTokens', 3200)
    ledger.reserve_native(ident, profile.BASE+':generateContent', 3200)
    snapshot = ledger.snapshot()
    assert snapshot['beta_dispatches'] == 2
    assert Decimal(snapshot['beta_reserved_usd']) == Decimal('.004320')
    assert Decimal(snapshot['lifetime_reserved_usd']) == Decimal('.21346973')
    assert snapshot['cap_usd'] == '1.00'
    with ledger._connect() as db:
        assert db.execute('SELECT classification FROM native_operation ORDER BY dispatch_rowid').fetchall() == [
            ('NON_BILLABLE_TOKEN_COUNT',), ('BILLABLE_GENERATION',)]


@pytest.mark.parametrize('scope,amount', [('lifetime', '.79085027'), ('hour', '.10'),
    ('day', '.25'), ('request', '.02')])
def test_caps_remain_conservative_including_old_holds(tmp_path, scope, amount):
    ledger = a.NativeSpendLedger(tmp_path/'spend.sqlite3', e.LIMITS, clock=lambda: 100000)
    ident = str(uuid4()); ledger.admit(ident)
    hour, day, request = 100000//3600, 100000//86400, ident
    if scope == 'lifetime':
        hour, day, request = 0, 0, str(uuid4())
    elif scope == 'day':
        hour, request = 0, str(uuid4())
    elif scope == 'hour':
        request = str(uuid4())
    with ledger._connect() as db:
        db.execute('INSERT INTO dispatch VALUES (?,?,?,?)', (request, amount, hour, day))
    with pytest.raises(BetaError):
        ledger.reserve_native(ident, profile.BASE+':generateContent', 3200)
    assert ledger.snapshot()['beta_dispatches'] == 1


@pytest.mark.parametrize('count', [None, True, -1, 0, 3300.0, 3300, 3301, 3984, 4095, 4096, 4097])
def test_margin_and_threshold_require_exact_original_count(count):
    native = cohort.native(c.request(30))
    evidence = receipt(native, count)
    result = e.classify(native, evidence)
    assert result.cache_state is (CacheState.CACHE_INELIGIBLE if type(count) is int and 0 < count <= 3300 else CacheState.UNKNOWN)
    assert not result.live_evidence
    if result.cache_state is CacheState.UNKNOWN:
        assert e.preflight(native, evidence, 1000, 100)['strategy'] == 'NO_OP'


@pytest.mark.parametrize('key', ['cachedContent', 'cached_content', 'thoughtSignature', 'session'])
def test_explicit_reference_and_wrong_receipt_remain_unknown(key):
    native = cohort.native(c.request(30))
    native['nested'] = {key: 'TEST_DATA_REF'}
    assert e.classify(native, receipt(native, 3200)).cache_state is CacheState.UNKNOWN
    native.pop('nested')
    evidence = receipt(native, 3200); evidence['body_sha256'] = '0'*64
    assert e.classify(native, evidence).cache_state is CacheState.UNKNOWN


@pytest.mark.parametrize('privacy,route', [(False, True), (True, False), (False, False)])
def test_privacy_precedes_any_economic_saving(privacy, route):
    native = cohort.native(c.request(40))
    assert e.preflight(native, receipt(native, 3200), 1000, 100, privacy=privacy, route_allowed=route)['strategy'] == 'STOP'


def test_core_privacy_block_never_forwards():
    pipeline = profile.pipeline(privacy=PrivacyStatus.BLOCKED)
    try:
        chat = f.render(c.request(40))
        with pytest.raises(GatewayError):
            pipeline.prepare(chat, p.encode(chat))
    finally:
        pipeline.shutdown_plugins()


@pytest.mark.parametrize('ratio', [20, 30, 40])
def test_synthetic_integrity_and_real_core_economics(ratio):
    original = c.request(ratio)
    optimized = f.distinct(original)
    before, after = cohort.estimated_tokens(original), cohort.estimated_tokens(optimized)
    ctx = c.context(original, before, after)
    assert f.integrity(original, optimized, ctx).status.value == 'PASS'
    assert optimized['messages'] == original['messages']
    assert optimized['tools'] == original['tools']
    assert optimized['response_format'] == original['response_format']
    original_units = {json.dumps(doc, sort_keys=True) for doc in original['retrieved_documents']}
    assert {json.dumps(doc, sort_keys=True) for doc in optimized['retrieved_documents']} == original_units
    native = cohort.native(original)
    q = e.quote(before, after, 100, e.classify(native, receipt(native, before)))
    # Fixture remains rejected by retained 2000-token minimum, despite positive
    # money savings. The core planner itself has no duplicate-size floor.
    assert q['accepted'] is False and q['reason'] == 'TOO_FEW_DUPLICATES'
    assert Decimal(q['modelled_net_usd']) > 0
    assert ctx.decision.selected_strategy.value == ('NO_OP' if ratio == 20 else 'DEDUPLICATE')


def test_equal_output_allowance_cancels_without_avoided_output_credit():
    native = cohort.native(c.request(40))
    applicability = e.classify(native, receipt(native, 3200))
    q = e.quote(3200, 2000, 100, applicability)
    assert q['baseline_output_reservation_usd'] == q['optimized_output_reservation_usd'] == '0.00192'
    assert Decimal(q['provider_gross_saving_usd']) == Decimal('.0009')
    assert Decimal(q['modelled_net_usd']) == Decimal('.0007967')
    assert Decimal(q['baseline_total_usd']) - Decimal(q['optimized_total_usd']) == Decimal(q['modelled_net_usd'])
    # An asymmetric genuine output increase must NOT be cancelled in core
    # economics. This closed fixture promises no increase in configured bound.
    assert q['incremental_output_reservation_usd'] == '0'
    assert q['count_tokens_reservation_usd'] == '0'


def test_thresholds_and_caps_are_byte_equal_except_proven_free_count_price():
    old, new = asdict(profile.LIMITS), asdict(e.LIMITS)
    assert {k for k in old if old[k] != new[k]} == {'count_reservation_usd'}
    assert e.LIMITS.minimum_duplicate_tokens == 2000
    assert e.LIMITS.maximum_added_latency_ms == 500
    assert e.LIMITS.minimum_modelled_net_saving_usd == '0.00025'


@pytest.mark.parametrize('quality,ms,reason', [('UNKNOWN', 100, 'QUALITY_BELOW_FLOOR'),
    ('FAIL', 100, 'QUALITY_BELOW_FLOOR'), ('PASS', 501, 'LATENCY_BUDGET_EXCEEDED')])
def test_quality_and_latency_not_weakened(quality, ms, reason):
    native = cohort.native(c.request(40))
    q = e.quote(3200, 1000, ms, e.classify(native, receipt(native, 3200)), quality=quality)
    assert not q['accepted'] and q['reason'] == reason


def test_unprofitable_and_below_dollar_floor_still_rejected():
    native = cohort.native(c.request(40))
    applicability = e.classify(native, receipt(native, 3200))
    high_cost = replace(e.LIMITS, execution_usd_per_second='0.05')
    q = e.quote(3200, 1000, 100, applicability, config=high_cost)
    assert not q['accepted'] and Decimal(q['modelled_net_usd']) < 0


def test_high_duplicate_test_data_can_pass_but_does_not_authorize_live():
    native = cohort.native(c.request(40))
    evidence = receipt(native, 3200)
    q = e.quote(3200, 1000, 100, e.classify(native, evidence))
    assert q['accepted']
    assert not e.classify(native, evidence).live_evidence


def test_historical_operation_proof_is_complete_and_adjustment_is_idempotent(tmp_path, monkeypatch):
    import audit
    import sqlite3
    from pathlib import Path

    # Reconcile the exact archived ledger boundary. Later authorized beta
    # dispatches remain in the real append-only ledger and are never deleted.
    source = audit.OUT/'siriusx-beta/run/spend.sqlite3'
    archived_end = audit.load(audit.OUT/'siriusx-beta2-gemini38-profile/run/budget.json')['after']['beta_dispatches']
    frozen = tmp_path/'historical-spend.sqlite3'
    real_connect = sqlite3.connect
    with real_connect(source) as original, real_connect(frozen) as isolated:
        original.backup(isolated)
    with real_connect(frozen) as isolated:
        isolated.execute('DELETE FROM dispatch WHERE rowid > ?', (archived_end,))
    def historical_connect(database, *args, **kwargs):
        if 'spend.sqlite3' in str(database):
            return real_connect(frozen)
        return real_connect(database, *args, **kwargs)
    monkeypatch.setattr(audit.sqlite3, 'connect', historical_connect)
    monkeypatch.setattr(audit, 'HERE', tmp_path)
    (tmp_path/'BILLING_RECONCILIATION.json').write_bytes(
        (Path(__file__).resolve().parents[1]/'BILLING_RECONCILIATION.json').read_bytes())
    save_reconciliation = audit.save_reconciliation
    first, second = save_reconciliation(), save_reconciliation()
    assert first == second
    assert first['operation_counts'] == {'NON_BILLABLE_TOKEN_COUNT': 70, 'BILLABLE_GENERATION': 49, 'OTHER': 0}
    assert first['historical_rows_deleted'] == 0
    assert Decimal(first['before_reserved_usd']) - Decimal(first['corrected_provider_reserved_view_usd']) == Decimal('.070')
    assert first['conservative_cap_hold_usd'] == first['before_reserved_usd']
    assert len({row['id'] for row in first['operations']}) == 119
    assert first['failed_generation_hold_retained']


@pytest.mark.parametrize('kind', ['numbers', 'unicode', 'constraint', 'schema'])
def test_protected_content_changes_fail_integrity(kind):
    original = c.request(40)
    optimized = f.distinct(original)
    ctx = c.context(original, 3200, 2000)
    if kind == 'schema':
        optimized['response_format'] = {}
    else:
        for doc in optimized['retrieved_documents']:
            text = doc['content']
            doc['content'] = (text.replace('2026-09-27', '2026-09-28') if kind == 'numbers' else
                              text.replace('नमस्ते🌍', '') if kind == 'unicode' else text.replace('Never', 'Always'))
    from siriusx_beta2.protocol import Stop
    with pytest.raises((Stop, ValueError)):
        f.integrity(original, optimized, ctx)
