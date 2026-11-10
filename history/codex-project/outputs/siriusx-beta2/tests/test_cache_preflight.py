"""Offline TEST DATA evidence cannot make the live Gemini profile eligible."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import sys

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'siriusx-beta-remediation'))
from cache_preflight import REAL, CacheEvidence, classify, conditional_quote, cohort, generate
from siriusx_beta2 import fixtures as f


@pytest.mark.parametrize('ratio',[10,20,30,40])
def test_real_gemini_unknown_never_becomes_eligible(ratio):
    cache = classify(REAL,provider='GEMINI',model=REAL.model,service=REAL.service)
    assert cache == 'UNKNOWN'
    result = conditional_quote(64000,64000-64000*ratio//100,100,cache=cache)
    assert not result['accepted'] and 'CACHE_ACCOUNTING_UNKNOWN' in result['rejected_gates']


@pytest.mark.parametrize('ratio,accepted',[ (10,False),(20,False),(30,True),(40,True)])
def test_density_threshold_and_all_costs_retained(ratio,accepted):
    result = conditional_quote(64000,64000-64000*ratio//100,100,cache='NOT_APPLICABLE')
    assert result['accepted'] is accepted
    assert Decimal(result['diagnostic_count_reservations_usd']) == Decimal('.002')
    assert Decimal(result['latency_penalty_usd']) == Decimal('.0001')
    assert Decimal(result['net_usd']) == (Decimal(result['provider_gross_lower_usd'])-
        Decimal(result['execution_usd'])-Decimal('.002')-Decimal('.0001'))
    if ratio == 10:
        assert 'TOO_FEW_DUPLICATES' in result['rejected_gates']
    if ratio == 20:
        assert 'SAVING_BELOW_THRESHOLD' in result['rejected_gates']


def test_positive_tokens_saving_with_bad_quality_or_latency_rejected():
    assert not conditional_quote(64000,38400,501,cache='NOT_APPLICABLE')['accepted']
    assert not conditional_quote(64000,38400,100,cache='NOT_APPLICABLE',quality='UNKNOWN')['accepted']


@pytest.mark.parametrize('wrong',['provider','model','service','source','verified'])
def test_evidence_must_match_exact_provider_model_service_and_be_verified(wrong):
    evidence = CacheEvidence('TEST_DATA','TEST_DATA_MODEL','TEST_DATA_SERVICE',verified=True,
        implicit_supported=False,explicit_supported=False,source='TEST_DATA_OFFLINE_FIXTURE',test_data=True)
    assert classify(evidence,provider=evidence.provider,model=evidence.model,service=evidence.service) == 'NOT_APPLICABLE'
    value = False if wrong == 'verified' else None if wrong == 'source' else 'DIFFERENT'
    assert classify(replace(evidence,**{wrong:value}),provider=evidence.provider,
                    model=evidence.model,service=evidence.service) == 'UNKNOWN'


def test_mock_exact_threshold_is_strict_and_not_a_gemini_capability():
    evidence = CacheEvidence('TEST_DATA','TEST_DATA_MODEL','TEST_DATA_SERVICE',verified=True,
        exact_minimum_tokens=1024,native_input_tokens=1023,source='TEST_DATA_ONLY',test_data=True)
    args = dict(provider=evidence.provider,model=evidence.model,service=evidence.service)
    assert classify(evidence,**args) == 'CACHE_INELIGIBLE'
    assert classify(replace(evidence,native_input_tokens=1024),**args) == 'UNKNOWN'
    assert classify(evidence,provider='GEMINI',model=REAL.model,service=REAL.service) == 'UNKNOWN'


@pytest.mark.parametrize('ratio',[10,20,30,40])
def test_chunk_set_duplicate_count_keeps_protected_values(ratio):
    request = cohort(ratio)
    distinct = f.distinct(request)
    assert len(request['retrieved_documents']) == 800
    assert len(distinct['retrieved_documents']) == 800-8*ratio
    for name in ('messages','tools','response_format'):
        assert distinct[name] == request[name]
    assert f.distinct(distinct) == distinct


def test_actual_frozen_strategy_and_full_integrity_checks_for_all_four_densities():
    result = generate()
    assert result['real_cache_ineligible_cases'] == result['real_cache_not_applicable_cases'] == 0
    for row in result['density_matrix']:
        assert row['checks']['quality'] == 'PASS'
        for name in ('numeric_integrity','negation_integrity','constraint_integrity','tool_chain_integrity',
                     'structured_output_integrity','protected_fact_integrity','provenance_integrity',
                     'stable_prefix_integrity'):
            assert row['checks'][name] == 'PASS'
        assert row['real_gemini_decision'] == 'NO_OP'
    reference = result['historical_medium_40_uncached_counterfactual']
    assert not reference['accepted'] and Decimal(reference['net_usd']) < 0

