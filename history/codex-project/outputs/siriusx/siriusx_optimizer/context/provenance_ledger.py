"""Immutable, caller-owned fact ledger. No persistence or telemetry export."""
from dataclasses import dataclass, field
from enum import StrEnum
import math
import re
from uuid import UUID, uuid4
from typing import Any, cast
from ..provenance import GroundingEvidence, ProvenanceFact, SourceType, VerificationStatus


class LocationKind(StrEnum):
    MESSAGE = "MESSAGE"
    SYSTEM = "SYSTEM"
    FEW_SHOT = "FEW_SHOT"
    RETRIEVED_DOCUMENT = "RETRIEVED_DOCUMENT"
    TOOL_SCHEMA = "TOOL_SCHEMA"


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceLocation:
    kind: LocationKind
    index: int

    def __post_init__(self):
        if type(self.kind) is not LocationKind or type(self.index) is not int or self.index < 0:
            raise ValueError("Invalid context source location")


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceDocument:
    """Temporary function input. Never retained inside ContextPlan."""
    location: SourceLocation
    source_type: SourceType
    source_reference: UUID
    text: str = field(repr=False)

    def __post_init__(self):
        if type(self.location) is not SourceLocation or type(self.source_type) is not SourceType or type(self.source_reference) is not UUID or self.source_reference.version != 4 or type(self.text) is not str:
            raise ValueError("Invalid context source")


@dataclass(frozen=True, slots=True, kw_only=True)
class FactAnnotation:
    """Trusted adapter assertion; request-supplied verification flags are ignored."""
    location: SourceLocation
    key: str = field(repr=False)
    value: str = field(repr=False)
    assertion: str = field(repr=False)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: float = 0.0

    def __post_init__(self):
        if type(self.location) is not SourceLocation or any(type(v) is not str or not v for v in (self.key, self.value, self.assertion)) or type(self.verification_status) is not VerificationStatus:
            raise ValueError("Invalid trusted fact annotation")
        if type(self.confidence) not in (int, float) or not math.isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise ValueError("Invalid fact confidence")


@dataclass(frozen=True, slots=True, kw_only=True)
class LedgerEntry:
    key: str = field(repr=False)
    claim_value: str = field(repr=False)
    location: SourceLocation
    fact: ProvenanceFact
    source_backed: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class FactConflict:
    key: str = field(repr=False)
    source_references: tuple[UUID, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ProvenanceLedger:
    entries: tuple[LedgerEntry, ...]
    conflicts: tuple[FactConflict, ...]

    @property
    def source_backed_facts(self):
        return tuple(entry for entry in self.entries if entry.source_backed)


CLAIM = re.compile(r"^(?:Fact:\s*)?([\w][\w \t’'-]{0,100}?)\s+(?:is|are|equals)\s+(.+?)[.]?$", re.I)
ASSIGNMENT = re.compile(r"^Fact:\s*([\w][\w \t’'-]{0,100}?)\s*=\s*(.+?)[.]?$", re.I)
RESTRICTION = re.compile(r"\b(?:not|never|must|may|shall|should|without|exclude|except|only)\b", re.I)


def build_ledger(sources: tuple[SourceDocument, ...], annotations: tuple[FactAnnotation, ...] = ()) -> ProvenanceLedger:
    """Literal declarative/Fact lines only; no embeddings or inferred truth.

    Independent source attribution does not itself prove factual accuracy.
    Verification must be attested by trusted annotations, and MODEL_OUTPUT
    additionally requires matching verified independent evidence. Contradictions
    are retained as disputed claims; the latest claim never silently wins.
    """
    if type(sources) is not tuple or any(type(s) is not SourceDocument for s in sources) or type(annotations) is not tuple or any(type(a) is not FactAnnotation for a in annotations):
        raise ValueError("Typed ledger inputs required")
    by_location = {s.location: s for s in sources}
    for source in sources:
        source.__post_init__()
    if len(by_location) != len(sources):
        raise ValueError("Unique context sources required")
    specs = []
    annotated = set()
    for annotation in annotations:
        annotation.__post_init__()
        source = cast(SourceDocument, by_location.get(annotation.location))
        if source is None or annotation.assertion not in source.text or annotation.value not in annotation.assertion:
            raise ValueError("Fact annotation lacks source support")
        marker = (annotation.location, annotation.key.casefold())
        if marker in annotated:
            raise ValueError("Duplicate fact annotation")
        annotated.add(marker)
        specs.append((source, annotation.key.casefold(), annotation.value, annotation.assertion, annotation.verification_status, annotation.confidence))
    for source in sources:
        if source.location.kind is LocationKind.TOOL_SCHEMA:
            continue
        for line in source.text.splitlines():
            line = line.strip()
            match = CLAIM.fullmatch(line) or ASSIGNMENT.fullmatch(line)
            if not match or RESTRICTION.search(line) or match[1].casefold().strip() in {"it", "this", "that", "they", "he", "she"}:
                continue
            key, value = match[1].strip().casefold(), match[2].strip()
            if (source.location, key) not in annotated:
                specs.append((source, key, value, line, VerificationStatus.UNVERIFIED, 0.0))
    by_key: dict[str, list[Any]] = {}
    support: dict[tuple[str, str], list[Any]] = {}
    independent = {SourceType.USER, SourceType.TOOL, SourceType.RETRIEVAL, SourceType.SYSTEM}
    for spec in specs:
        by_key.setdefault(spec[1], []).append(spec)
        if spec[0].source_type in independent and spec[4] is VerificationStatus.VERIFIED:
            support.setdefault(spec[1:3], []).append(spec)
    keys = tuple(by_key)
    disputed = {key for key, claims in by_key.items() if len({spec[2] for spec in claims}) > 1}
    entries = []
    independent = {SourceType.USER, SourceType.TOOL, SourceType.RETRIEVAL, SourceType.SYSTEM}
    for source, key, value, assertion, status, confidence in specs:
        grounding: tuple[GroundingEvidence, ...] = ()
        if source.source_type is SourceType.MODEL_OUTPUT:
            supporters = support.get((key, value), ())
            if supporters and key not in disputed:
                grounding = tuple(GroundingEvidence(value=assertion, source_type=spec[0].source_type,
                    source_reference=spec[0].source_reference, confidence=spec[5]) for spec in supporters)
                status = VerificationStatus.VERIFIED
                confidence = min(confidence if confidence else max(s[5] for s in supporters), max(s[5] for s in supporters))
            elif status is VerificationStatus.VERIFIED:
                raise ValueError("Model verification requires independent evidence")
        if key in disputed:
            status, confidence = VerificationStatus.DISPUTED, 0.0
            grounding = ()
        fact = ProvenanceFact(fact_id=uuid4(), value=assertion, source_type=source.source_type,
            source_reference=source.source_reference, verification_status=status, confidence=confidence, grounding=grounding)
        source_backed = source.source_type in {SourceType.USER, SourceType.TOOL, SourceType.RETRIEVAL} or (
            source.source_type is SourceType.SYSTEM and status is VerificationStatus.VERIFIED)
        entries.append(LedgerEntry(key=key, claim_value=value, location=source.location, fact=fact, source_backed=source_backed))
    conflicts = tuple(FactConflict(key=key, source_references=tuple(dict.fromkeys(s[0].source_reference for s in by_key[key]))) for key in keys if key in disputed)
    return ProvenanceLedger(entries=tuple(entries), conflicts=conflicts)
