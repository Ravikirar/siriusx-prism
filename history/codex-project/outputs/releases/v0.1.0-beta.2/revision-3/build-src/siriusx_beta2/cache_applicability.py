"""Content-blind cache applicability. Only trusted adapter metadata enters.

Eligibility is not a cache-benefit guarantee. A mock's evidence cannot permit
live traffic to the Gemini profile. No nonce or absent usage proves a miss.
"""
from dataclasses import dataclass
from enum import StrEnum
import math


class CacheState(StrEnum):
    CACHE_BENEFIT_KNOWN = 'CACHE_BENEFIT_KNOWN'
    CACHE_ELIGIBLE = 'CACHE_ELIGIBLE'
    CACHE_INELIGIBLE = 'CACHE_INELIGIBLE'
    NOT_APPLICABLE = 'NOT_APPLICABLE'
    UNKNOWN = 'UNKNOWN'


class CacheReason(StrEnum):
    CACHE_UNSUPPORTED_BY_MODEL = 'CACHE_UNSUPPORTED_BY_MODEL'
    BELOW_CACHE_MINIMUM = 'BELOW_CACHE_MINIMUM'
    NO_REUSABLE_PREFIX = 'NO_REUSABLE_PREFIX'
    CACHE_EXPLICITLY_DISABLED = 'CACHE_EXPLICITLY_DISABLED'
    ONE_SHOT_SYNTHETIC = 'ONE_SHOT_SYNTHETIC'
    CACHE_STATUS_UNKNOWN = 'CACHE_STATUS_UNKNOWN'
    CACHE_REQUIREMENTS_MET = 'CACHE_REQUIREMENTS_MET'
    CACHE_BENEFIT_OBSERVED = 'CACHE_BENEFIT_OBSERVED'
    EXPLICIT_CACHE_NOT_REFERENCED = 'EXPLICIT_CACHE_NOT_REFERENCED'
    EVIDENCE_MISMATCH = 'EVIDENCE_MISMATCH'
    EVIDENCE_CONFLICT = 'EVIDENCE_CONFLICT'


class EvidenceSource(StrEnum):
    GEMINI_MODEL_DOCUMENTATION = 'GEMINI_MODEL_DOCUMENTATION'
    OFFICIAL_PROVIDER_DOCUMENTATION = 'OFFICIAL_PROVIDER_DOCUMENTATION'
    LOCAL_MOCK_IMPLEMENTATION = 'LOCAL_MOCK_IMPLEMENTATION_TEST_DATA'
    UNVERIFIED = 'UNVERIFIED'


@dataclass(frozen=True)
class CacheRules:
    provider: str
    model: str
    service: str
    source: EvidenceSource
    verified: bool = False
    implicit_supported: bool | None = None
    explicit_supported: bool | None = None
    implicit_minimum_tokens: int | None = None
    disable_control_supported: bool = False
    requires_reusable_prefix: bool = False
    documented_one_shot_exclusion: bool = False

    def __post_init__(self):
        if (not isinstance(self.source,EvidenceSource) or
            any(type(getattr(self,k)) is not bool for k in ('verified','disable_control_supported',
                    'requires_reusable_prefix','documented_one_shot_exclusion')) or
            any(v is not None and type(v) is not bool for v in (self.implicit_supported,self.explicit_supported)) or
            (self.implicit_minimum_tokens is not None and
             (type(self.implicit_minimum_tokens) is not int or self.implicit_minimum_tokens <= 0))):
            raise ValueError('CACHE_RULES_INVALID')


@dataclass(frozen=True)
class CacheRequestMetadata:
    provider: str
    model: str
    service: str
    input_tokens: int | None = None
    exact_input_count: bool = False
    explicit_cache_attached: bool | None = None
    verified_disable_control_applied: bool = False
    reusable_prefix: bool | None = None
    documented_one_shot: bool = False
    cached_input_tokens: int | None = None

    def __post_init__(self):
        if (any(type(getattr(self,k)) is not bool for k in ('exact_input_count',
                'verified_disable_control_applied','documented_one_shot')) or
            any(v is not None and type(v) is not bool for v in (self.explicit_cache_attached,self.reusable_prefix)) or
            any(v is not None and (type(v) is not int or not 0 <= v <= 10000000)
                for v in (self.input_tokens,self.cached_input_tokens)) or
            (self.cached_input_tokens is not None and self.input_tokens is not None and
             self.cached_input_tokens > self.input_tokens)):
            raise ValueError('CACHE_METADATA_INVALID')


@dataclass(frozen=True)
class CacheApplicability:
    cache_state: CacheState
    cache_reason_code: CacheReason
    cache_evidence_source: EvidenceSource
    cache_confidence: float

    def __post_init__(self):
        if (not isinstance(self.cache_state,CacheState) or not isinstance(self.cache_reason_code,CacheReason)
            or not isinstance(self.cache_evidence_source,EvidenceSource)
            or type(self.cache_confidence) not in (int,float) or not math.isfinite(self.cache_confidence)
            or not 0 <= self.cache_confidence <= 1):
            raise ValueError('CACHE_CLASSIFICATION_INVALID')
        reasons={CacheState.CACHE_BENEFIT_KNOWN:{CacheReason.CACHE_BENEFIT_OBSERVED},
            CacheState.CACHE_ELIGIBLE:{CacheReason.CACHE_REQUIREMENTS_MET},
            CacheState.CACHE_INELIGIBLE:{CacheReason.BELOW_CACHE_MINIMUM,CacheReason.NO_REUSABLE_PREFIX,
                                      CacheReason.ONE_SHOT_SYNTHETIC},
            CacheState.NOT_APPLICABLE:{CacheReason.CACHE_UNSUPPORTED_BY_MODEL,CacheReason.CACHE_EXPLICITLY_DISABLED,
                                      CacheReason.EXPLICIT_CACHE_NOT_REFERENCED},
            CacheState.UNKNOWN:{CacheReason.CACHE_STATUS_UNKNOWN,CacheReason.EVIDENCE_MISMATCH,CacheReason.EVIDENCE_CONFLICT}}
        if (self.cache_reason_code not in reasons[self.cache_state] or
            self.cache_state is not CacheState.UNKNOWN and (self.cache_confidence!=1 or
                self.cache_evidence_source is EvidenceSource.UNVERIFIED)):
            raise ValueError('CACHE_CLASSIFICATION_INVALID')

    @property
    def missing_accounting_bypass_allowed(self):
        return self.cache_state in {CacheState.CACHE_INELIGIBLE,CacheState.NOT_APPLICABLE}

    @property
    def live_evidence(self):
        return self.cache_evidence_source not in {EvidenceSource.LOCAL_MOCK_IMPLEMENTATION,EvidenceSource.UNVERIFIED}

    def metadata(self):
        return {'cache_state':self.cache_state.value,'cache_reason_code':self.cache_reason_code.value,
                'cache_evidence_source':self.cache_evidence_source.value,'cache_confidence':self.cache_confidence}


def classify_cache(request, rules):
    if not isinstance(request,CacheRequestMetadata) or not isinstance(rules,CacheRules):
        raise TypeError('CACHE_METADATA_REQUIRED')
    def result(state,reason,confidence=1.0):
        return CacheApplicability(state,reason,rules.source,confidence)
    unknown = lambda reason=CacheReason.CACHE_STATUS_UNKNOWN: result(CacheState.UNKNOWN,reason,0.0)
    if (request.provider,request.model,request.service) != (rules.provider,rules.model,rules.service):
        return unknown(CacheReason.EVIDENCE_MISMATCH)
    if not rules.verified or rules.source is EvidenceSource.UNVERIFIED:
        return unknown()
    observed = request.cached_input_tokens is not None and request.cached_input_tokens > 0
    absent = rules.implicit_supported is False and rules.explicit_supported is False
    disabled = rules.disable_control_supported and request.verified_disable_control_applied
    if observed:
        if absent or disabled:
            return unknown(CacheReason.EVIDENCE_CONFLICT)
        return result(CacheState.CACHE_BENEFIT_KNOWN,CacheReason.CACHE_BENEFIT_OBSERVED)
    if request.explicit_cache_attached is True:
        if rules.explicit_supported is False or disabled:
            return unknown(CacheReason.EVIDENCE_CONFLICT)
        return (result(CacheState.CACHE_ELIGIBLE,CacheReason.CACHE_REQUIREMENTS_MET)
                if rules.explicit_supported is True else unknown())
    if absent:
        return result(CacheState.NOT_APPLICABLE,CacheReason.CACHE_UNSUPPORTED_BY_MODEL)
    if disabled:
        return result(CacheState.NOT_APPLICABLE,CacheReason.CACHE_EXPLICITLY_DISABLED)
    # Unknown attachment cannot rule out an explicit-cache benefit. These are
    # adapter-derived fields, never client-supplied optimization flags.
    explicit_excluded = rules.explicit_supported is False or request.explicit_cache_attached is False
    if not explicit_excluded:
        return unknown()
    if rules.implicit_supported is False:
        return result(CacheState.NOT_APPLICABLE,CacheReason.EXPLICIT_CACHE_NOT_REFERENCED)
    if rules.implicit_supported is not True:
        return unknown()
    if rules.requires_reusable_prefix and request.reusable_prefix is False:
        return result(CacheState.CACHE_INELIGIBLE,CacheReason.NO_REUSABLE_PREFIX)
    if rules.documented_one_shot_exclusion and request.documented_one_shot:
        return result(CacheState.CACHE_INELIGIBLE,CacheReason.ONE_SHOT_SYNTHETIC)
    if (rules.implicit_minimum_tokens is not None and request.exact_input_count and
            request.input_tokens is not None and request.input_tokens > 0):
        if request.input_tokens < rules.implicit_minimum_tokens:
            return result(CacheState.CACHE_INELIGIBLE,CacheReason.BELOW_CACHE_MINIMUM)
        if not rules.requires_reusable_prefix or request.reusable_prefix is True:
            return result(CacheState.CACHE_ELIGIBLE,CacheReason.CACHE_REQUIREMENTS_MET)
    return unknown()


GEMINI_RULES = CacheRules('GEMINI','gemini-3.1-flash-lite','GEMINI_DEVELOPER_GENERATE_CONTENT',
    EvidenceSource.GEMINI_MODEL_DOCUMENTATION,verified=True,implicit_supported=True,explicit_supported=True)

