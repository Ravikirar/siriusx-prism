"""Formal cache proofs and fixed-policy eligibility; all matrices offline."""
from dataclasses import replace
from decimal import Decimal
import itertools
import json
from pathlib import Path
import sys

import pytest
from siriusx_beta2.cache_applicability import (CacheRules,CacheRequestMetadata,CacheState,CacheReason,
    CacheApplicability,EvidenceSource,classify_cache,GEMINI_RULES)
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.economics import quote_uncached
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.contracts import ProviderCapabilities,ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus,QualityStatus,FallbackAction
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.evaluation import CheckCode

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'siriusx-beta-remediation'))
from cache_preflight import cohort

MOCK=CacheRules('TEST_DATA','TEST_DATA_MODEL','TEST_DATA_SERVICE',EvidenceSource.LOCAL_MOCK_IMPLEMENTATION,
    verified=True,implicit_supported=True,explicit_supported=False,implicit_minimum_tokens=65000)
REQUEST=CacheRequestMetadata('TEST_DATA','TEST_DATA_MODEL','TEST_DATA_SERVICE',
    input_tokens=64000,exact_input_count=True,explicit_cache_attached=False)


def matrix_classification(size,state):
    rules={CacheState.CACHE_ELIGIBLE:replace(MOCK,implicit_minimum_tokens=1),
        CacheState.CACHE_INELIGIBLE:replace(MOCK,implicit_minimum_tokens=200000),
        CacheState.NOT_APPLICABLE:replace(MOCK,implicit_supported=False),
        CacheState.UNKNOWN:replace(MOCK,implicit_minimum_tokens=None)}[state]
    result=classify_cache(replace(REQUEST,input_tokens=size),rules)
    assert result.cache_state is state
    return result


@pytest.mark.parametrize('reason',[CacheReason.CACHE_STATUS_UNKNOWN,CacheReason.EVIDENCE_CONFLICT])
def test_unproven_classification_cannot_claim_ineligible(reason):
    with pytest.raises(ValueError,match='CACHE_CLASSIFICATION_INVALID'):
        CacheApplicability(CacheState.CACHE_INELIGIBLE,reason,EvidenceSource.GEMINI_MODEL_DOCUMENTATION,1)


@pytest.mark.parametrize('confidence',[0,.9,True,float('nan')])
def test_uncertain_classification_cannot_authorize_cache_bypass(confidence):
    with pytest.raises(ValueError,match='CACHE_CLASSIFICATION_INVALID'):
        CacheApplicability(CacheState.CACHE_INELIGIBLE,CacheReason.BELOW_CACHE_MINIMUM,
                           EvidenceSource.OFFICIAL_PROVIDER_DOCUMENTATION,confidence)


@pytest.mark.parametrize('size,ratio,state',list(itertools.product(
    [4000,27000,64000,100000],[0,5,10,20,30,40],
    [CacheState.CACHE_ELIGIBLE,CacheState.CACHE_INELIGIBLE,CacheState.NOT_APPLICABLE,CacheState.UNKNOWN])))
def test_96_case_eligibility_matrix(size,ratio,state):
    classification=matrix_classification(size,state)
    after=size-size*ratio//100
    if size>65000:
        with pytest.raises(ValueError,match='BETA_ECONOMICS_INVALID'):
            quote_uncached(BetaConfig(),size,after,100,classification)
        return
    q=quote_uncached(BetaConfig(),size,after,100,classification)
    expected=size==64000 and ratio in (30,40) and state in (CacheState.CACHE_INELIGIBLE,CacheState.NOT_APPLICABLE)
    assert q.accepted is expected
    if q.accepted:
        assert Decimal(q.modelled_net_lower_usd)>0
        assert Decimal(q.modelled_net_percent)>=Decimal('3')
    assert Decimal(q.diagnostic_count_reservations_usd)==Decimal('.002')
    assert Decimal(q.modelled_net_lower_usd)==(Decimal(q.provider_gross_lower_usd)-Decimal(q.execution_usd)
        -Decimal(q.diagnostic_count_reservations_usd)-Decimal(q.latency_penalty_usd))


@pytest.mark.parametrize('count,expected',[(64999,CacheState.CACHE_INELIGIBLE),
    (65000,CacheState.CACHE_ELIGIBLE),(65001,CacheState.CACHE_ELIGIBLE)])
def test_exact_threshold_boundary_not_context_window(count,expected):
    c=classify_cache(replace(REQUEST,input_tokens=count),MOCK)
    assert c.cache_state is expected
    assert not c.live_evidence


@pytest.mark.parametrize('change',[{'exact_input_count':False},{'input_tokens':None},{'explicit_cache_attached':None}])
def test_estimated_or_missing_evidence_does_not_prove_ineligibility(change):
    rules=replace(MOCK,explicit_supported=True) if change.get('explicit_cache_attached','absent') is None else MOCK
    assert classify_cache(replace(REQUEST,**change),rules).cache_state is CacheState.UNKNOWN


def test_doc_disabled_unsupported_explicit_only_and_known_benefit_states():
    assert classify_cache(REQUEST,replace(MOCK,disable_control_supported=True)).cache_state is CacheState.CACHE_INELIGIBLE
    disabled=classify_cache(replace(REQUEST,verified_disable_control_applied=True),
                           replace(MOCK,disable_control_supported=True))
    assert disabled.cache_state is CacheState.NOT_APPLICABLE and disabled.cache_reason_code is CacheReason.CACHE_EXPLICITLY_DISABLED
    unsupported=classify_cache(REQUEST,replace(MOCK,implicit_supported=False))
    assert unsupported.cache_reason_code is CacheReason.CACHE_UNSUPPORTED_BY_MODEL
    explicit_only=classify_cache(REQUEST,replace(MOCK,implicit_supported=False,explicit_supported=True))
    assert explicit_only.cache_state is CacheState.NOT_APPLICABLE
    known=classify_cache(replace(REQUEST,cached_input_tokens=1000),MOCK)
    assert known.cache_state is CacheState.CACHE_BENEFIT_KNOWN and not known.missing_accounting_bypass_allowed


@pytest.mark.parametrize('field',['provider','model','service'])
def test_mismatched_evidence_cannot_authorize_route(field):
    c=classify_cache(replace(REQUEST,**{field:'TEST_SECRET_秘密'}),MOCK)
    assert c.cache_state is CacheState.UNKNOWN
    assert 'TEST_SECRET' not in json.dumps(c.metadata())


@pytest.mark.parametrize('nonce_like',[False,True])
def test_real_gemini_unique_no_prefix_missing_or_zero_cache_stays_unknown(nonce_like):
    req=CacheRequestMetadata(GEMINI_RULES.provider,GEMINI_RULES.model,GEMINI_RULES.service,
        input_tokens=64000,exact_input_count=True,explicit_cache_attached=False,
        documented_one_shot=nonce_like,reusable_prefix=False,cached_input_tokens=0)
    assert classify_cache(req,GEMINI_RULES).cache_state is CacheState.UNKNOWN


def test_prefix_and_one_shot_only_when_provider_contract_requires_them():
    no_prefix=replace(REQUEST,reusable_prefix=False)
    assert classify_cache(no_prefix,replace(MOCK,implicit_minimum_tokens=None)).cache_state is CacheState.UNKNOWN
    proof=classify_cache(no_prefix,replace(MOCK,requires_reusable_prefix=True))
    assert proof.cache_reason_code is CacheReason.NO_REUSABLE_PREFIX
    proof=classify_cache(replace(REQUEST,documented_one_shot=True),replace(MOCK,documented_one_shot_exclusion=True))
    assert proof.cache_reason_code is CacheReason.ONE_SHOT_SYNTHETIC


def test_contradictory_observed_cache_and_no_cache_rules_are_unknown():
    assert classify_cache(replace(REQUEST,cached_input_tokens=1000),
        replace(MOCK,implicit_supported=False)).cache_reason_code is CacheReason.EVIDENCE_CONFLICT


@pytest.mark.parametrize('latency',[float('nan'),float('inf'),-1,'TEST_SECRET',True])
def test_bad_economic_metadata_is_sanitized(latency):
    with pytest.raises(ValueError,match='BETA_ECONOMICS_INVALID') as caught:
        quote_uncached(BetaConfig(),64000,38400,latency,classify_cache(REQUEST,MOCK))
    assert 'TEST_SECRET' not in str(caught.value)


@pytest.mark.parametrize('quality',['FAIL','WARN','UNKNOWN'])
def test_quality_and_latency_cannot_be_bypassed_by_positive_token_saving(quality):
    c=classify_cache(REQUEST,MOCK)
    assert not quote_uncached(BetaConfig(),64000,38400,100,c,quality=quality).accepted
    assert not quote_uncached(BetaConfig(),64000,38400,501,c).accepted


def context_for(original):
    original['model']='TEST_DATA_MODEL'
    pricing=ProviderPricing(provider='TEST_DATA',model='TEST_DATA_MODEL',input_cost_per_million=.25,
        cached_input_cost_per_million=.025,output_cost_per_million=1.5)
    caps=ProviderCapabilities(provider='TEST_DATA',model='TEST_DATA_MODEL',supports_prompt_cache=False,
        supports_native_compaction=False,supports_streaming=True,supports_tools=True,supports_vision=False,
        context_window=1048576,cache_minimum_tokens=0,cache_requires_exact_prefix=False)
    return f.context(original,pricing,caps,.000029)


@pytest.mark.parametrize('ratio,state',[(30,CacheState.CACHE_INELIGIBLE),(40,CacheState.CACHE_INELIGIBLE),
                                      (30,CacheState.NOT_APPLICABLE),(40,CacheState.NOT_APPLICABLE)])
def test_all_newly_eligible_cases_frozen_quality_and_fallback_privacy_matrix(ratio,state):
    original=cohort(ratio);ctx=context_for(original)
    result=f.DeduplicateStrategy().execute(original,ctx)
    assert result.success
    evaluated=f.integrity(original,result.transformed_request,ctx)
    assert evaluated.status is QualityStatus.PASS
    assert result.transformed_request['messages']==original['messages']
    assert result.transformed_request['tools']==original['tools']
    assert result.transformed_request['response_format']==original['response_format']
    fail=replace(evaluated,status=QualityStatus.FAIL,confidence=0,
                 failed_checks=(CheckCode.NUMERICAL,),numerical_integrity=QualityStatus.FAIL)
    gate=FallbackController().handle_execution(result,ctx.features,ctx.pricing,ctx.capabilities,ctx.policy,
        destination_route_allowed=True,evaluation=fail)
    assert not gate.use_optimized and gate.fallback_action is FallbackAction.RAW_FORWARD
    for features in (replace(ctx.features,privacy_status=PrivacyStatus.BLOCKED),
                     replace(ctx.features,original_route_allowed=False)):
        gate=FallbackController().handle_execution(result,features,ctx.pricing,ctx.capabilities,ctx.policy,
            destination_route_allowed=True,evaluation=fail)
        assert not gate.use_optimized and gate.fallback_action is FallbackAction.STOP


@pytest.mark.parametrize('fault',['number','negation','constraint','tool','schema','entity','prefix','provenance'])
def test_corrupted_transform_fails_before_it_can_be_forwarded(fault):
    original=cohort(40);ctx=context_for(original);optimized=f.distinct(original)
    if fault=='number':optimized['messages'][3]['content']='{"quantity":500}'
    elif fault=='negation':optimized['messages'][0]['content']=optimized['messages'][0]['content'].replace('must not','must')
    elif fault=='constraint':optimized['messages'][0]['content']=optimized['messages'][0]['content'].replace('only version','any version')
    elif fault=='tool':optimized['messages'][3]['tool_call_id']='wrong'
    elif fault=='schema':optimized['response_format']['json_schema']['schema']['properties']['quantity']['type']='string'
    elif fault=='entity':optimized['retrieved_documents'][0]['content']='TEST_SECRET_秘密'
    elif fault=='prefix':optimized['messages'][0]['content']='Changed static prefix'
    else:optimized['retrieved_documents'][0]['source']='MODEL_OUTPUT_UNVERIFIED'
    with pytest.raises(Exception) as caught:
        f.integrity(original,optimized,ctx)
    assert 'TEST_SECRET' not in str(caught.value)

