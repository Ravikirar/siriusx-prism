"""Ephemeral fact provenance. These content-bearing objects are NOT telemetry."""
from dataclasses import dataclass, field
from enum import StrEnum
import math
from uuid import UUID


class SourceType(StrEnum):
    USER = "USER"
    TOOL = "TOOL"
    RETRIEVAL = "RETRIEVAL"
    SYSTEM = "SYSTEM"
    MODEL_OUTPUT = "MODEL_OUTPUT"


class VerificationStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    DISPUTED = "DISPUTED"


def _identity(value):
    if type(value) is not UUID or value.version != 4:
        raise ValueError("Opaque UUID4 reference required")


def _confidence(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid provenance confidence")


@dataclass(frozen=True, slots=True, kw_only=True)
class GroundingEvidence:
    """A trusted adapter's independently verified evidence, not inferred by this module."""
    value: str = field(repr=False)
    source_type: SourceType
    source_reference: UUID
    confidence: float

    def __post_init__(self):
        if type(self.value) is not str or not self.value or type(self.source_type) is not SourceType or self.source_type is SourceType.MODEL_OUTPUT:
            raise ValueError("Independent evidence required")
        _identity(self.source_reference)
        _confidence(self.confidence)


@dataclass(frozen=True, slots=True, kw_only=True)
class ProvenanceFact:
    """Important fact supplied by a trusted adapter; never serialized or retained globally.

    Source identity is not verification. MODEL_OUTPUT defaults to UNVERIFIED and
    may be VERIFIED only with matching independent evidence. Values remain raw
    in caller-owned memory; no export, logging, hashing, or persistence API exists.
    """
    fact_id: UUID
    value: str = field(repr=False)
    source_type: SourceType
    source_reference: UUID
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = 0.0
    grounding: tuple[GroundingEvidence, ...] = field(default=(), repr=False)

    def __post_init__(self):
        _identity(self.fact_id)
        _identity(self.source_reference)
        _confidence(self.confidence)
        if type(self.value) is not str or not self.value or type(self.source_type) is not SourceType or type(self.verification_status) is not VerificationStatus:
            raise ValueError("Invalid provenance fact")
        if type(self.grounding) is not tuple or any(type(e) is not GroundingEvidence for e in self.grounding):
            raise ValueError("Invalid grounding evidence")
        for evidence in self.grounding:
            evidence.__post_init__()
        if any(e.value != self.value for e in self.grounding):
            raise ValueError("Grounding must support the exact fact")
        if self.source_type is SourceType.MODEL_OUTPUT and self.verification_status is VerificationStatus.VERIFIED:
            if not self.grounding or self.confidence > max(e.confidence for e in self.grounding):
                raise ValueError("Model output requires independent grounding")


def provenance_preserved(original: tuple[ProvenanceFact, ...], optimized: tuple[ProvenanceFact, ...]) -> bool:
    """Preserve important values, attribution, verification, and confidence exactly.

    New important facts and promotions require separate evidence review rather
    than being authorized by an optimization evaluator.
    """
    if type(original) is not tuple or type(optimized) is not tuple or any(type(f) is not ProvenanceFact for f in original + optimized):
        raise ValueError("Typed provenance tuples required")
    for fact in original + optimized:
        fact.__post_init__()
    before = {f.fact_id: f for f in original}
    after = {f.fact_id: f for f in optimized}
    return len(before) == len(original) and len(after) == len(optimized) and before == after
