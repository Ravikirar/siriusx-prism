import copy
from decimal import Decimal
import json
from pathlib import Path
import sys

import pytest

OUT = Path(__file__).resolve().parents[2]
for folder in ('siriusx-optimized-beta-preflight', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT / folder))

import beta_tranche as beta
import count_only
import high_duplicate_cohort as cohort
import mini_worker
import native_protocol as protocol


@pytest.fixture(scope='module')
def history():
    root = OUT/'siriusx-optimized-mini-tranche-resume'
    return json.loads((root/'run/state.json').read_text()), json.loads((root/'run/operations.json').read_text())


def test_pair_c_503_is_provider_error_and_c_optimized_absent(history):
    state, ops = history
    assert state['stop_reason'] == 'PROVIDER_TRANSIENT_503'
    assert ops[-1]['pair'] == 'C' and ops[-1]['route'] == 'DIRECT'
    assert ops[-1]['http_status'] == 503
    assert not any(op['pair'] == 'C' and op['route'] == 'SIRIUSX' for op in ops)
    assert len(state['pairs']) == 2 and all(row['completed'] for row in state['pairs'])


def test_live_proof_only_completed_pairs_and_no_cache_credit(history):
    state, _ = history
    result = beta.aggregate(state['pairs'], provider_attempts=6, provider_failures=2,
                            quality_evaluations=2)
    assert result['completed_pairs'] == 2
    assert result['provider_input_gross_saving_usd'] == '0.00329025'
    assert Decimal(result['modelled_net_saving_usd']) > 0
    assert all(0 < row['optimization_latency_ms'] < 500 for row in result['completed_pair_metrics'])
    assert all(row['quality'] == row['integrity'] == 'PASS' for row in result['completed_pair_metrics'])
    assert all(row['direct_provider_cost_usd'] != row['optimized_provider_cost_usd']
               for row in result['completed_pair_metrics'])


def test_independent_direct_failure_isolated_without_counterpart():
    breaker = beta.ProviderCircuitBreaker()
    assert beta.direct_disposition(503, breaker) == 'NEXT_INDEPENDENT_PAIR'
    assert not breaker.open
    assert beta.direct_disposition(200, breaker) == 'OPTIMIZED_PRECHECK'
    assert breaker.consecutive == 0


@pytest.mark.parametrize('status', [429, 500, 502, 503, 599])
def test_three_consecutive_provider_errors_open_breaker(status):
    breaker = beta.ProviderCircuitBreaker()
    assert beta.direct_disposition(status, breaker) == 'NEXT_INDEPENDENT_PAIR'
    assert beta.direct_disposition(status, breaker) == 'NEXT_INDEPENDENT_PAIR'
    assert beta.direct_disposition(status, breaker) == 'STOP_TRANCHE'
    assert beta.direct_disposition(200, breaker) == 'STOP_TRANCHE'


def test_recent_failure_ratio_opens_at_four_of_ten():
    breaker = beta.ProviderCircuitBreaker()
    for status in (503, 200, 503, 200, 503, 200, 200, 200, 200):
        assert breaker.record(status) is False
    assert breaker.record(503) is True
    assert breaker.open


@pytest.mark.parametrize('status', [400, 401, 403, 422])
def test_other_http_errors_stop_without_raw_fallback(status):
    assert beta.direct_disposition(status, beta.ProviderCircuitBreaker()) == 'STOP_TRANCHE'


def test_hard_gate_rollback_blocks_optimized_dispatch_and_retains_prior_pair(history):
    state, _ = history
    prior = beta.aggregate(state['pairs'], provider_attempts=6, provider_failures=2)
    assert beta.optimized_disposition({'eligible': False}, beta.ProviderCircuitBreaker()) == 'STOP_TRANCHE'
    after = beta.aggregate(state['pairs'] + [{'pair': 'X', 'completed': False}],
                           provider_attempts=7, provider_failures=2)
    assert after['completed_pairs'] == prior['completed_pairs']
    assert after['modelled_net_saving_usd'] == prior['modelled_net_saving_usd']


def test_incomplete_mock_and_tampered_pairs_excluded(history):
    state, _ = history
    for change in ({'completed': False}, {'before_receipt': {'source': 'TEST_DATA'}},
                   {'optimized': {'http_status': 503}}, {'economics': {'accepted': False}}):
        row = copy.deepcopy(state['pairs'][0]); row.update(change)
        assert beta.completed_pair(row) is None
    bad = copy.deepcopy(state['pairs'][0]); bad['optimized']['integrity_quality'] = 'FAIL'
    assert beta.completed_pair(bad) is None
    bad = copy.deepcopy(state['pairs'][0]); bad['optimized']['cache_state'] = 'UNKNOWN'
    assert beta.completed_pair(bad) is None
    bad = copy.deepcopy(state['pairs'][0]); bad['optimized']['optimization_ms'] = 501
    assert beta.completed_pair(bad) is None
    with pytest.raises(ValueError, match='DUPLICATE_MATCHED_PAIR'):
        beta.aggregate([state['pairs'][0]] * 2, provider_attempts=4, provider_failures=0)


def test_distinct_offline_mix_keeps_native_qualification_unknown():
    values = [beta.offline_candidate(i, cohort, protocol) for i in range(1, 26)]
    assert len(values) == len({x['original_body_sha256'] for x in values}) == 25
    assert {x['exact_duplicate_units'] for x in values} == {18, 20, 21}
    assert {x['style'] for x in values} == {'plain', 'unicode_hindi', 'numerical',
                                           'negation', 'structured_tool'}
    assert all(x['offline_integrity'] == 'PASS' and x['cache_state'] == 'UNKNOWN'
               and not x['live_eligible'] for x in values)


def test_exact_native_count_body_source_privacy_and_worker_gates(history):
    row = history[0]['pairs'][0]
    original = mini_worker.original(65)
    transformed, integrity = cohort.transform(original)
    before, after = cohort.native(original), cohort.native(transformed)
    qualified = beta.qualify_exact(before, after, row['before_receipt'], row['after_receipt'],
                                   count_only, quality=integrity['quality'])
    assert qualified['eligible'] and qualified['provider_measured']
    assert beta.optimized_disposition(qualified, beta.ProviderCircuitBreaker()) == 'SIRIUSX_DEDUPLICATE_ONLY'
    assert not beta.qualify_exact(before, after, None, None, count_only)['eligible']
    changed = copy.deepcopy(before); changed['contents'][-1]['parts'][0]['text'] += ' changed'
    assert not beta.qualify_exact(changed, after, row['before_receipt'], row['after_receipt'],
                                  count_only)['eligible']
    mocked = dict(row['before_receipt'], source='TEST_DATA')
    assert not beta.qualify_exact(before, after, mocked, row['after_receipt'], count_only)['eligible']
    for options in ({'privacy': False}, {'route_allowed': False}, {'capacity_ready': False},
                    {'quality': 'FAIL'}, {'added_ms': 501}):
        result = beta.qualify_exact(before, after, row['before_receipt'], row['after_receipt'],
                                    count_only, **options)
        assert not result['eligible']
        assert beta.optimized_disposition(result, beta.ProviderCircuitBreaker()) == 'STOP_TRANCHE'
    explicit = dict(before, cachedContent='test-cache')
    assert not beta.qualify_exact(explicit, after, row['before_receipt'], row['after_receipt'],
                                  count_only)['eligible']


def test_new_true_65_percent_cannot_borrow_historical_75_percent_receipt(history):
    _, _, new_original = beta.candidate(1, cohort)
    transformed, _ = cohort.transform(new_original)
    old = history[0]['pairs'][0]
    result = beta.qualify_exact(cohort.native(new_original), cohort.native(transformed),
                                old['before_receipt'], old['after_receipt'], count_only)
    assert not result['eligible']
    assert result['cache_state'] == 'UNKNOWN'


def test_spend_subcap_and_existing_caps_without_any_ledger_write():
    base = dict(tranche_reserved='0', lifetime_reserved='0.37399798', daily_reserved='0',
                hourly_reserved='0', request_reserved='0')
    assert beta.reserve_admissible(**base)
    assert beta.reserve_admissible(**dict(base, tranche_reserved='0.215605'))
    for change in ({'tranche_reserved': '0.22'}, {'lifetime_reserved': '0.999'},
                   {'daily_reserved': '0.249'}, {'hourly_reserved': '0.099'},
                   {'request_reserved': '0.019'}, {'amount': '0.02'}):
        assert not beta.reserve_admissible(**dict(base, **change))
    assert beta.MAX_PAIRS == 25 and beta.MAX_GENERATIONS == 50
    assert 50 * beta.PER_GENERATION_RESERVATION_USD <= beta.TRANCHE_SUBCAP_USD


def test_aggregation_denominators_and_no_success_inference_from_empty():
    empty = beta.aggregate([], provider_attempts=1, provider_failures=1,
                           quality_evaluations=0, quality_failures=0)
    assert empty['completed_pairs'] == 0 and empty['aggregate_gross_saving_percent'] is None
    assert empty['provider_failure_rate_percent'] == '100'
    assert empty['quality_failure_rate_percent'] is None
    with pytest.raises(ValueError):
        beta.aggregate([], provider_attempts=0, provider_failures=1)


def test_no_network_key_or_dispatch_api_in_offline_control():
    source = (OUT/'siriusx-optimized-beta-preflight/beta_tranche.py').read_text(encoding='utf-8')
    assert all(text not in source for text in ('httpx', 'requests.', 'AsyncClient', 'api_key',
                                                'x-goog-api-key', 'reserve_native(', 'send('))
