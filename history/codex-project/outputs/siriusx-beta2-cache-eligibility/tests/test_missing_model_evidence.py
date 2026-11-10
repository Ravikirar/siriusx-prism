"""Offline conservative checks; observed counts are not cache thresholds."""
from dataclasses import replace

import pytest

from siriusx_beta2.cache_applicability import (
    CacheRequestMetadata, CacheState, GEMINI_RULES, classify_cache,
)
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.economics import quote_uncached


def request():
    return CacheRequestMetadata(
        GEMINI_RULES.provider, GEMINI_RULES.model, GEMINI_RULES.service,
        input_tokens=64000, exact_input_count=True,
        explicit_cache_attached=False,
    )


@pytest.mark.parametrize('count', [1, 1023, 1024, 2048, 2584, 4096, 64000])
def test_no_documented_minimum_cannot_authorize_any_observed_size(count):
    # These are arbitrary TEST DATA observations, not T or boundary proofs.
    metadata = replace(request(), input_tokens=count, cached_input_tokens=0)
    classification = classify_cache(metadata, GEMINI_RULES)
    assert classification.cache_state is CacheState.UNKNOWN
    assert not classification.missing_accounting_bypass_allowed


@pytest.mark.parametrize('ratio', [20, 30, 40])
def test_real_profile_rejects_even_profitable_uncached_counterfactual(ratio):
    classification = classify_cache(request(), GEMINI_RULES)
    quote = quote_uncached(BetaConfig(), 64000, 64000*(100-ratio)//100,
                           100, classification)
    assert not quote.accepted


@pytest.mark.parametrize('changes', [
    {'verified': False}, {'implicit_supported': None},
    {'implicit_minimum_tokens': None},
])
def test_incomplete_model_capabilities_remain_unknown(changes):
    classification = classify_cache(request(), replace(GEMINI_RULES, **changes))
    assert classification.cache_state is CacheState.UNKNOWN


def test_unknown_model_is_not_covered_by_flash_lite_evidence():
    classification = classify_cache(replace(request(), model='TEST_DATA_UNKNOWN_MODEL'), GEMINI_RULES)
    assert classification.cache_state is CacheState.UNKNOWN


def test_explicit_cached_content_cannot_enter_ineligible_cohort():
    classification = classify_cache(replace(request(), explicit_cache_attached=True), GEMINI_RULES)
    assert classification.cache_state is CacheState.CACHE_ELIGIBLE
    assert not classification.missing_accounting_bypass_allowed


@pytest.mark.parametrize('bad', ['TEST_SECRET_秘密', True, -1, 64001, float('nan')])
def test_malformed_cached_usage_refused_without_echoing_value(bad):
    with pytest.raises(ValueError, match='CACHE_METADATA_INVALID') as caught:
        replace(request(), cached_input_tokens=bad)
    assert 'TEST_SECRET' not in str(caught.value)
