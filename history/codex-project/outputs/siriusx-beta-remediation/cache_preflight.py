"""Offline evidence and dedup preflight. Not an application strategy gate.

All hypothetical capabilities/counts are explicitly TEST DATA. Real Gemini
evidence remains UNKNOWN; this file cannot dispatch to any provider.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'outputs/siriusx-beta2'))
sys.path.insert(0,str(ROOT/'outputs/siriusx-beta'))
from siriusx_beta2.config import BetaConfig
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.contracts import ProviderPricing, ProviderCapabilities
from siriusx_optimizer.strategies.base import clone_payload


@dataclass(frozen=True)
class CacheEvidence:
    provider: str
    model: str
    service: str
    verified: bool = False
    implicit_supported: bool | None = None
    explicit_supported: bool | None = None
    verified_disabled_on_this_request: bool = False
    exact_minimum_tokens: int | None = None
    native_input_tokens: int | None = None
    source: str | None = None
    test_data: bool = False


def classify(evidence, *, provider, model, service):
    # Absence of evidence is never a negative capability assertion. Evidence
    # from a different model/service cannot be generalized to this request.
    if (not evidence.verified or not evidence.source or
            (evidence.provider,evidence.model,evidence.service) != (provider,model,service)):
        return 'UNKNOWN'
    if evidence.verified_disabled_on_this_request:
        return 'NOT_APPLICABLE'
    if evidence.implicit_supported is False and evidence.explicit_supported is False:
        return 'NOT_APPLICABLE'
    if (type(evidence.exact_minimum_tokens) is int and evidence.exact_minimum_tokens > 0 and
            type(evidence.native_input_tokens) is int and
            0 < evidence.native_input_tokens < evidence.exact_minimum_tokens):
        return 'CACHE_INELIGIBLE'
    return 'UNKNOWN'


REAL = CacheEvidence('GEMINI','gemini-3.1-flash-lite','GEMINI_DEVELOPER_API',
    verified=True,implicit_supported=True,explicit_supported=True,
    source='https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite')


def conditional_quote(before,after,added_ms,*,quality='PASS',cache='UNKNOWN'):
    """Conservative uncached counterfactual, never an invoice or live quote."""
    config = BetaConfig()
    if not 0 < after <= before <= config.maximum_request_tokens or added_ms < 0:
        raise ValueError('OFFLINE_PREFLIGHT_ARGUMENT_INVALID')
    before,after = Decimal(before),Decimal(after)
    removed,ratio = before-after,(before-after)/before
    baseline = before*config.money('input_usd_per_million')/1000000
    target = (after*config.money('input_usd_per_million')+
        config.maximum_output_tokens*config.money('output_usd_per_million'))/1000000
    seconds = Decimal(str(added_ms))/1000
    billed = max(Decimal('.1'),(seconds/Decimal('.1')).to_integral_value(rounding=ROUND_CEILING)*Decimal('.1'))
    execution = billed*config.money('execution_usd_per_second')+config.money('execution_request_fee_usd')
    counts = 2*config.money('count_reservation_usd')
    latency = seconds*config.money('latency_penalty_usd_per_second')
    gross = baseline-target
    net = gross-execution-counts-latency
    percent = net/baseline*100
    rejected = []
    if cache not in {'NOT_APPLICABLE','CACHE_INELIGIBLE'}:
        rejected.append('CACHE_ACCOUNTING_UNKNOWN')
    if quality != 'PASS':
        rejected.append('QUALITY_NOT_PASS')
    if added_ms > config.maximum_added_latency_ms:
        rejected.append('LATENCY_BUDGET_EXCEEDED')
    if removed < config.minimum_duplicate_tokens or ratio < config.money('minimum_duplicate_ratio'):
        rejected.append('TOO_FEW_DUPLICATES')
    if (gross < config.money('minimum_provider_gross_saving_usd') or
            gross/baseline*100 < config.money('minimum_provider_gross_saving_percent') or
            net <= 0 or net < config.money('minimum_modelled_net_saving_usd') or
            percent < config.money('minimum_modelled_net_saving_percent')):
        rejected.append('SAVING_BELOW_THRESHOLD')
    return {'accepted':not rejected,'rejected_gates':rejected,'cache_impact':cache,
        'original_input_tokens':int(before),'forwarded_input_tokens':int(after),'duplicate_ratio':str(ratio),
        'cache_discount_destroyed_usd':'0' if cache in {'NOT_APPLICABLE','CACHE_INELIGIBLE'} else None,
        'baseline_lower_usd':str(baseline),'optimized_upper_usd':str(target),
        'provider_gross_lower_usd':str(gross),'avoided_input_charge_usd':str(removed*config.money('input_usd_per_million')/1000000),
        'execution_usd':str(execution),'diagnostic_count_reservations_usd':str(counts),
        'latency_penalty_usd':str(latency),'net_usd':str(net),'net_percent':str(percent),
        'money_basis':'CONFIGURED_UNCACHED_COUNTERFACTUAL_NOT_INVOICE',
        'token_basis':'TEST_DATA_ONLY_NOT_NATIVE_COUNTS'}


def cohort(ratio):
    # Public synthetic docs, identical source+content copies; same set semantics
    # as previous study. 20/30% are new offline fixtures, not prior live data.
    original,_ = f.fixture('LARGE_40','0'*32)
    unique_count = 800-800*ratio//100
    first = original['retrieved_documents'][0]['content']
    docs = [{'content':first.replace('U000000',f'U{i:06d}'),
             'source':f'SYNTHETIC_U{i:06d}'} for i in range(unique_count)]
    for i in range(800-unique_count):
        docs.append(clone_payload(docs[i]))
    original['retrieved_documents'] = docs
    return original


def generate():
    result=[]
    for ratio in (10,20,30,40):
        original = cohort(ratio)
        original['model'] = 'TEST_DATA'
        pricing = ProviderPricing(provider='TEST_DATA_CACHE_UNSUPPORTED',model='TEST_DATA',
            input_cost_per_million=.25,cached_input_cost_per_million=.025,output_cost_per_million=1.5)
        capabilities = ProviderCapabilities(provider='TEST_DATA_CACHE_UNSUPPORTED',model='TEST_DATA',
            context_window=1048576,supports_tools=True,supports_streaming=True,supports_prompt_cache=False,
            supports_native_compaction=False,supports_vision=False,
            cache_minimum_tokens=0,cache_requires_exact_prefix=False)
        # This context only executes frozen deterministic integrity checks.
        # Its study policy is not an economic acceptance policy. The separate
        # conditional quotes below use every unchanged approved beta threshold.
        context = f.context(original,pricing,capabilities,Decimal('.000029'))
        optimized,checks = f.transform(original,context)
        assert len(optimized['retrieved_documents']) == 800-8*ratio
        assert optimized['messages'] == original['messages']
        assert optimized['tools'] == original['tools']
        assert optimized['response_format'] == original['response_format']
        assert f.distinct(original) == f.distinct(optimized)
        before,after = 64000,64000-64000*ratio//100
        actual_cache = classify(REAL,provider='GEMINI',model=REAL.model,service=REAL.service)
        result.append({'document_duplicate_density_percent':ratio,'checks':checks,
            'immutable_protected_messages_tools_and_schema':True,'no_live_provider_calls':True,
            'conditional_known_cache_test_data_at_100ms':conditional_quote(before,after,100,cache='NOT_APPLICABLE'),
            'conditional_known_cache_test_data_at_500ms':conditional_quote(before,after,500,cache='NOT_APPLICABLE'),
            'real_gemini_classification':actual_cache,
            'real_gemini_decision':'NO_OP',
            'real_gemini_would_be_ineligible_even_if_tokens_fall':not conditional_quote(before,after,100,cache=actual_cache)['accepted']})
    reference = conditional_quote(27125,16373,100,cache='NOT_APPLICABLE')
    reference['token_basis'] = 'HISTORICAL_NATIVE_GEMINI_MEDIUM_40_COUNTS'
    reference['cache_impact'] = 'HYPOTHETICAL_VERIFIED_NO_CACHE_NOT_REAL_CLASSIFICATION'
    reference['real_cache_classification'] = 'UNKNOWN'
    return {'real_model_evidence':asdict(REAL),'real_cache_ineligible_cases':0,
        'real_cache_not_applicable_cases':0,'real_cache_unknown_requests_tranche1':20,
        'offline_hypothetical_test_data_only':True,'deduplication_enabled':False,'density_matrix':result,
        'historical_medium_40_uncached_counterfactual':reference,
        'historical_large_40':{'original_input_tokens':68249,'forwarded_input_tokens':41049,
            'quality':'PASS','uncached_usage_gross_usd':'0.00680000','real_cache_classification':'UNKNOWN',
            'current_beta_size_gate':'INELIGIBLE_ORIGINAL_EXCEEDS_65000'}}


if __name__ == '__main__':
    destination = Path(__file__).resolve().parent/'cache-dedup-preflight.json'
    destination.write_text(json.dumps(generate(),indent=2),encoding='utf-8')
    print('OFFLINE_CACHE_PREFLIGHT_WRITTEN_NO_PROVIDER_CALLS')

