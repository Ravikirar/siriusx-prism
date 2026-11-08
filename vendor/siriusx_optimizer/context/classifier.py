"""Ephemeral context intelligence. ContextPlan is NOT a planner/telemetry input."""
from typing import cast
from dataclasses import dataclass
from enum import StrEnum
import json
from uuid import UUID, uuid4
from ..contracts import Contract
from ..ephemeral_index import unit_key
from ..provenance import SourceType
from ..structure import StructureConfig, inspect_structure, _message
from ..plugins.execution import invoke_method
from ..plugins.registration import CallbackKind

from ..tokenization import HeuristicTokenCounter, TokenCount
from .active_state import (ActiveTaskState, BranchAnnotation, BranchStatus, build_active_state, extract_anchors)
from .provenance_ledger import (FactAnnotation, LocationKind, ProvenanceLedger, SourceDocument, SourceLocation, build_ledger)
from .query_rewriter import EntityMention, QueryRewrite, ReferentHint, RewriteStatus, rewrite_follow_up


class ContextKind(StrEnum):
    INVARIANT_CONTEXT = "INVARIANT_CONTEXT"
    ACTIVE_TASK_STATE = "ACTIVE_TASK_STATE"
    HISTORICAL_CONTEXT = "HISTORICAL_CONTEXT"
    RETRIEVED_EVIDENCE = "RETRIEVED_EVIDENCE"
    TOOL_SCHEMA_CONTEXT = "TOOL_SCHEMA_CONTEXT"


class ContextError(ValueError):
    """Fixed message only, with no payload-bearing exception chain."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextAnnotations:
    """Trusted adapter hints, separate from untrusted request extensions."""
    branches: tuple[BranchAnnotation, ...] = ()
    facts: tuple[FactAnnotation, ...] = ()
    entities: tuple[EntityMention, ...] = ()
    referents: tuple[ReferentHint, ...] = ()
    resolved_decisions: frozenset[SourceLocation] = frozenset()
    protected_locations: frozenset[SourceLocation] = frozenset()
    deduplicate_document_indices: frozenset[int] = frozenset()

    def __post_init__(self):
        for values, expected in ((self.branches, BranchAnnotation), (self.facts, FactAnnotation),
                (self.entities, EntityMention), (self.referents, ReferentHint)):
            if type(values) is not tuple or any(type(v) is not expected for v in values):
                raise ValueError("Typed context annotations required")
            for value in values:
                value.__post_init__()
        for values in (self.resolved_decisions, self.protected_locations):
            if type(values) is not frozenset or any(type(v) is not SourceLocation for v in values):
                raise ValueError("Typed context locations required")
        if type(self.deduplicate_document_indices) is not frozenset or any(type(i) is not int or i < 0 for i in self.deduplicate_document_indices):
            raise ValueError("Trusted duplicate indices required")


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextUnit:
    location: SourceLocation
    source_reference: UUID  # Opaque UUID4; never a content hash.
    category: ContextKind
    estimated_tokens: int
    protected: bool
    pruning_candidate: bool
    deduplication_candidate: bool

    def __post_init__(self):
        if type(self.location) is not SourceLocation or type(self.source_reference) is not UUID or self.source_reference.version != 4 or type(self.category) is not ContextKind or type(self.estimated_tokens) is not int or self.estimated_tokens < 0 or any(type(v) is not bool for v in (self.protected, self.pruning_candidate, self.deduplication_candidate)):
            raise ValueError("Invalid classified context metadata")
        if self.protected and (self.pruning_candidate or self.deduplication_candidate):
            raise ValueError("Protected context cannot be removable")


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextOpportunities(Contract):
    """Only this derived metadata may feed candidate projection construction.

    Counts exclude framing not represented by the classified units, may overlap,
    and are estimates. They do not establish quality or economic eligibility.
    """
    classified_unit_count: int
    safe_pruning_candidate_tokens: int
    exact_duplicate_candidate_tokens: int
    safe_deduplication_candidate_tokens: int
    compaction_candidate_tokens: int
    protected_context_tokens: int
    preserve_context_required: bool
    tokenizer_confidence: float
    tokenizer_exact: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextPlan:
    """Caller-owned content-bearing plan, with no export/persistence API.

    Raw objective/anchor/fact/query fields hide from repr. No original message
    arrays, credentials, full-prompt digests, embeddings, or global state exist.
    The frozen RequestPlanner still accepts metadata contracts only.
    """
    units: tuple[ContextUnit, ...]
    active_state: ActiveTaskState
    provenance: ProvenanceLedger
    query_rewrite: QueryRewrite
    retained_locations: tuple[SourceLocation, ...]
    opportunities: ContextOpportunities


def _text(message):
    content = message["content"]
    if content is None:
        return ""
    if type(content) is str:
        return content
    return "\n".join(part["text"] for part in content if part["type"] in {"text", "input_text"})


def _sources(request, counter, config):
    sources, counts, confidences, defaults, protected = [], {}, {}, {}, set()
    role_source = {"system": SourceType.SYSTEM, "developer": SourceType.SYSTEM, "user": SourceType.USER,
        "assistant": SourceType.MODEL_OUTPUT, "tool": SourceType.TOOL}
    def add(kind, index, text, source_type, count, confidence, category, guarded=False):
        location = SourceLocation(kind=kind, index=index)
        sources.append(SourceDocument(location=location, source_type=source_type, source_reference=uuid4(), text=text))
        counts[location], confidences[location], defaults[location] = count, confidence, category
        if guarded:
            protected.add(location)
    if "system" in request:
        count, _, confidence, _ = _message({"role": "system", "content": request["system"]}, counter, config)
        add(LocationKind.SYSTEM, 0, request["system"], SourceType.SYSTEM, count, confidence, ContextKind.INVARIANT_CONTEXT, True)
    for kind, group in ((LocationKind.FEW_SHOT, request.get("few_shot_examples", [])), (LocationKind.MESSAGE, request["messages"])):
        for index, message in enumerate(group):
            count, images, confidence, static = _message(message, counter, config)
            invariant = message["role"] in {"system", "developer"} or kind is LocationKind.FEW_SHOT and message.get("static", True) is True
            category = ContextKind.INVARIANT_CONTEXT if invariant else ContextKind.RETRIEVED_EVIDENCE if message["role"] == "tool" else ContextKind.HISTORICAL_CONTEXT
            guarded = invariant or bool(images) or "tool_calls" in message or message.get("protected") is True
            add(kind, index, _text(message), role_source[message["role"]], count, confidence, category, guarded)
    for index, document in enumerate(request.get("retrieved_documents", [])):
        count = invoke_method(counter, "count", document["content"], kind=CallbackKind.TEXT_COUNTER)
        if type(count) is not TokenCount:
            raise ValueError("Typed token count required")
        add(LocationKind.RETRIEVED_DOCUMENT, index, document["content"], SourceType.RETRIEVAL,
            count.estimated_token_count + config.document_overhead_tokens, count.tokenizer_confidence, ContextKind.RETRIEVED_EVIDENCE,
            any(document.get(key) is True for key in ("protected", "static", "required")))
    for index, tool in enumerate(request.get("tools", [])):
        serialized = json.dumps(tool, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        count = invoke_method(counter, "count", serialized, kind=CallbackKind.TEXT_COUNTER)
        if type(count) is not TokenCount:
            raise ValueError("Typed token count required")
        add(LocationKind.TOOL_SCHEMA, index, serialized, SourceType.SYSTEM, count.estimated_token_count,
            count.tokenizer_confidence, ContextKind.TOOL_SCHEMA_CONTEXT, True)
    return tuple(sources), counts, confidences, defaults, protected


def _build(request, annotations, counter, config, minimum_referent_confidence):
    if type(request) is not dict or type(annotations) is not ContextAnnotations or type(config) is not StructureConfig:
        raise ValueError("Typed context inputs required")
    annotations.__post_init__()
    inspect_structure(request, counter, config)  # Validate supported content; no rewriting.
    sources, counts, confidences, defaults, protected = _sources(request, counter, config)
    locations = set(counts)
    if (annotations.protected_locations | annotations.resolved_decisions) - locations or any(
        i >= len(request.get("retrieved_documents", [])) for i in annotations.deduplicate_document_indices):
        raise ValueError("Context annotation references missing source")
    protected.update(annotations.protected_locations)
    ledger = build_ledger(sources, annotations.facts)
    state = build_active_state(sources, annotations.branches, annotations.resolved_decisions)
    rewrite = rewrite_follow_up(sources, state, mentions=annotations.entities, hints=annotations.referents,
        minimum_confidence=minimum_referent_confidence)
    active = {a.location for a in state.hard_constraints} | {d.location for d in state.unresolved_decisions}
    if state.objective is not None:
        active.add(state.objective.location)
    users = tuple(s for s in sources if s.location.kind is LocationKind.MESSAGE and s.source_type is SourceType.USER)
    if users and state.active_message_indices:
        active.add(users[-1].location)
    required = {SourceLocation(kind=LocationKind.MESSAGE, index=i) for i in rewrite.required_message_indices}
    if rewrite.status is RewriteStatus.REWRITTEN:
        active.update(required)
    for source in sources:
        if extract_anchors(source) or "```" in source.text or "~~~" in source.text:
            protected.add(source.location)
    protected.update(e.location for e in ledger.entries)  # Including model claims and conflicts.
    protected.update(active)
    required.update(protected)
    inferred_closed = {i for branch in state.branches if branch.status in {BranchStatus.RESOLVED, BranchStatus.DEAD} for i in branch.message_indices}
    authorized_closed = {i for branch in state.branches if branch.pruning_authorized for i in branch.message_indices}
    exact_duplicates, safe_duplicates = set(), set()
    documents = request.get("retrieved_documents", [])
    seen = set()
    for index, document in enumerate(documents):
        key = unit_key(document)
        if document["content"] and key in seen:
            location = SourceLocation(kind=LocationKind.RETRIEVED_DOCUMENT, index=index)
            exact_duplicates.add(location)
            if index in annotations.deduplicate_document_indices and location not in protected and rewrite.status is not RewriteStatus.PRESERVE_CONTEXT:
                safe_duplicates.add(location)
        seen.add(key)
    units = []
    for source in sources:
        location = source.location
        category = defaults[location]
        if category is ContextKind.HISTORICAL_CONTEXT and location in active and location.index not in inferred_closed:
            category = ContextKind.ACTIVE_TASK_STATE
        guarded = location in protected
        prune = (location.kind is LocationKind.MESSAGE and location.index in authorized_closed and location not in required and
            category is ContextKind.HISTORICAL_CONTEXT and rewrite.status is not RewriteStatus.PRESERVE_CONTEXT)
        units.append(ContextUnit(location=location, source_reference=source.source_reference, category=category,
            estimated_tokens=counts[location], protected=guarded, pruning_candidate=prune, deduplication_candidate=location in safe_duplicates))
    opportunities = ContextOpportunities(classified_unit_count=len(units),
        safe_pruning_candidate_tokens=sum(u.estimated_tokens for u in units if u.pruning_candidate),
        exact_duplicate_candidate_tokens=sum(counts[location] for location in exact_duplicates),
        safe_deduplication_candidate_tokens=sum(counts[location] for location in safe_duplicates),
        compaction_candidate_tokens=sum(u.estimated_tokens for u in units if u.category is ContextKind.HISTORICAL_CONTEXT and not u.protected and
            u.location not in required and rewrite.status is not RewriteStatus.PRESERVE_CONTEXT),
        protected_context_tokens=sum(u.estimated_tokens for u in units if u.protected),
        preserve_context_required=rewrite.status is RewriteStatus.PRESERVE_CONTEXT,
        tokenizer_confidence=min(confidences.values(), default=0.0), tokenizer_exact=False)
    # Merely advisory: the request itself is returned neither modified nor copied.
    retained = tuple(u.location for u in units if not u.pruning_candidate and not u.deduplication_candidate)
    return ContextPlan(units=tuple(units), active_state=state, provenance=ledger, query_rewrite=rewrite,
        retained_locations=retained, opportunities=opportunities)


def build_context_plan(request: dict, *, annotations: ContextAnnotations = ContextAnnotations(), token_counter=None,
        structure_config: StructureConfig = StructureConfig(), minimum_referent_confidence: float = 0.9) -> ContextPlan:
    """Return an ephemeral plan; only opportunities is a metadata export contract.

    There are no logs, writes, network calls, embeddings, content digests, or caches.
    Request-supplied lifecycle/entity/verification flags never grant authority.
    """
    failed = False
    result = None
    try:
        result = _build(request, annotations, token_counter if token_counter is not None else HeuristicTokenCounter(),
            structure_config, minimum_referent_confidence)
    except Exception:
        failed = True
    if failed:
        del request, annotations, token_counter
        raise ContextError("Context analysis failed")
    return cast(ContextPlan, result)
