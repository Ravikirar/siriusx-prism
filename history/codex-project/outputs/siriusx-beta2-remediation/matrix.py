"""96-case fixed-policy matrix. TEST DATA counts, never live cache proof."""
from dataclasses import replace
from decimal import Decimal
import itertools,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'outputs/siriusx-beta2'),str(ROOT/'outputs/siriusx-beta')]
from siriusx_beta2.cache_applicability import CacheState,CacheRules,CacheRequestMetadata,EvidenceSource,classify_cache,GEMINI_RULES
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.economics import quote_uncached


def generate():
    config=BetaConfig();rows=[]
    states=[CacheState.CACHE_ELIGIBLE,CacheState.CACHE_INELIGIBLE,CacheState.NOT_APPLICABLE,CacheState.UNKNOWN]
    base=CacheRules('TEST_DATA','TEST_DATA_MODEL','TEST_DATA_SERVICE',EvidenceSource.LOCAL_MOCK_IMPLEMENTATION,
                   verified=True,implicit_supported=True,explicit_supported=False)
    for (name,size),ratio,state in itertools.product(
        [('small',4000),('medium',27000),('large',64000),('very_large',100000)],[0,5,10,20,30,40],states):
        rules={CacheState.CACHE_ELIGIBLE:replace(base,implicit_minimum_tokens=1),
            CacheState.CACHE_INELIGIBLE:replace(base,implicit_minimum_tokens=200000),
            CacheState.NOT_APPLICABLE:replace(base,implicit_supported=False),CacheState.UNKNOWN:base}[state]
        data=CacheRequestMetadata(base.provider,base.model,base.service,input_tokens=size,
            exact_input_count=True,explicit_cache_attached=False)
        classified=classify_cache(data,rules)
        assert classified.cache_state is state
        row={'size':name,'input_tokens_TEST_DATA':size,'duplicate_density_percent':ratio,
            'forwarded_tokens_TEST_DATA':size-size*ratio//100,'cache':classified.metadata(),
            'live_evidence':False,'added_latency_TEST_DATA_ms':100,'quality':'PASS'}
        if size>config.maximum_request_tokens:
            row.update(strategy='STOP',accepted=False,reason='REQUEST_EXCEEDS_65000',quote=None)
        else:
            q=quote_uncached(config,size,row['forwarded_tokens_TEST_DATA'],100,classified)
            row.update(strategy='DEDUPLICATE_ELIGIBLE_OFFLINE' if q.accepted else 'NO_OP',
                       accepted=q.accepted,reason=q.reason,quote=q.metadata())
        rows.append(row)
    known=[r for r in rows if r['accepted']]
    real=classify_cache(CacheRequestMetadata(GEMINI_RULES.provider,GEMINI_RULES.model,GEMINI_RULES.service,
        input_tokens=64000,exact_input_count=True,explicit_cache_attached=False),GEMINI_RULES)
    assert real.cache_state is CacheState.UNKNOWN
    return {'cases':96,'eligible_offline_TEST_DATA':len(known),'rejected':96-len(known),
        'over_size_cap':sum(r['size']=='very_large' for r in rows),'real_Gemini_classification':real.metadata(),
        'real_Gemini_eligible_cases':0,'new_provider_calls':0,'configured_prices':'UNCHANGED_CALIBRATED_GEMINI_SNAPSHOT_NOT_LIVE_PRICES',
        'cache_credit_usd':'0','output_saving_credit_usd':'0','count_reservations_usd':'0.002',
        'eligible_gross_range_usd':[min(Decimal(r['quote']['provider_gross_lower_usd']) for r in known).__str__(),
                                  max(Decimal(r['quote']['provider_gross_lower_usd']) for r in known).__str__()],
        'eligible_net_range_usd':[min(Decimal(r['quote']['modelled_net_lower_usd']) for r in known).__str__(),
                                max(Decimal(r['quote']['modelled_net_lower_usd']) for r in known).__str__()],
        'rows':rows}


if __name__=='__main__':
    value=generate()
    Path(__file__).with_name('cache-matrix.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in value.items() if k!='rows'}))
