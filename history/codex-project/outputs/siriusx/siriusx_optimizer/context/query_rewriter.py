"""Literal contextualization only after sufficiently confident referent resolution."""
from dataclasses import dataclass, field
from enum import StrEnum
import math
from .active_state import FOLLOW_UP, TOPIC_SWITCH, ActiveTaskState
from .provenance_ledger import LocationKind, SourceDocument
from ..provenance import SourceType


class EntityKind(StrEnum):
    PERSON = "PERSON"
    OBJECT = "OBJECT"
    TOPIC = "TOPIC"
    ORGANIZATION = "ORGANIZATION"
    GROUP = "GROUP"


class RewriteStatus(StrEnum):
    REWRITTEN = "REWRITTEN"
    PRESERVE_CONTEXT = "PRESERVE_CONTEXT"
    NOT_NEEDED = "NOT_NEEDED"


class RewriteReason(StrEnum):
    RESOLVED_REFERENT = "RESOLVED_REFERENT"
    AMBIGUOUS_REFERENT = "AMBIGUOUS_REFERENT"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    TOPIC_SWITCH = "TOPIC_SWITCH"
    SELF_CONTAINED = "SELF_CONTAINED"
    UNSUPPORTED_ANTECEDENT = "UNSUPPORTED_ANTECEDENT"


def _confidence(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid referent confidence")


@dataclass(frozen=True, slots=True, kw_only=True)
class EntityMention:
    message_index: int
    text: str = field(repr=False)
    kind: EntityKind
    confidence: float

    def __post_init__(self):
        _confidence(self.confidence)
        if type(self.message_index) is not int or self.message_index < 0 or type(self.text) is not str or not self.text or type(self.kind) is not EntityKind:
            raise ValueError("Invalid trusted entity mention")


@dataclass(frozen=True, slots=True, kw_only=True)
class ReferentHint:
    follow_up_message_index: int
    antecedent_message_index: int
    referent: str = field(repr=False)
    confidence: float

    def __post_init__(self):
        _confidence(self.confidence)
        if any(type(i) is not int or i < 0 for i in (self.follow_up_message_index, self.antecedent_message_index)) or type(self.referent) is not str or not self.referent:
            raise ValueError("Invalid trusted referent hint")


@dataclass(frozen=True, slots=True, kw_only=True)
class QueryRewrite:
    original_query: str = field(repr=False)
    rewritten_query: str | None = field(repr=False)
    referent: str | None = field(repr=False)
    status: RewriteStatus
    reason: RewriteReason
    confidence: float
    required_message_indices: tuple[int, ...]


def rewrite_follow_up(sources: tuple[SourceDocument, ...], state: ActiveTaskState, *, mentions: tuple[EntityMention, ...] = (),
        hints: tuple[ReferentHint, ...] = (), minimum_confidence: float = 0.9) -> QueryRewrite:
    _confidence(minimum_confidence)
    messages = {s.location.index: s for s in sources if s.location.kind is LocationKind.MESSAGE}
    users = tuple(s for s in messages.values() if s.source_type is SourceType.USER)
    for mention in mentions:
        mention.__post_init__()
        if mention.message_index not in messages or mention.text not in messages[mention.message_index].text:
            raise ValueError("Entity mention lacks literal source support")
    for hint in hints:
        hint.__post_init__()
        if hint.follow_up_message_index not in messages or hint.antecedent_message_index not in messages or hint.referent not in messages[hint.antecedent_message_index].text or hint.antecedent_message_index >= hint.follow_up_message_index:
            raise ValueError("Referent hint lacks literal source support")
        if messages[hint.follow_up_message_index].source_type is not SourceType.USER:
            raise ValueError("Follow-up source must be user supplied")
    if not users:
        return QueryRewrite(original_query="", rewritten_query=None, referent=None, status=RewriteStatus.NOT_NEEDED,
            reason=RewriteReason.SELF_CONTAINED, confidence=0.0, required_message_indices=())
    latest = users[-1]
    all_indices = tuple(messages)
    query = latest.text
    # The built-in linguistic rules cover English. Other scripts must not be
    # declared self-contained merely because an English pronoun did not match.
    unsupported_language = any(character.isalpha() and not character.isascii() for character in query)
    dependent = FOLLOW_UP.search(query) is not None or unsupported_language
    if not dependent:
        return QueryRewrite(original_query=query, rewritten_query=None, referent=None, status=RewriteStatus.NOT_NEEDED,
            reason=RewriteReason.SELF_CONTAINED, confidence=1.0, required_message_indices=(latest.location.index,))
    if TOPIC_SWITCH.search(query):
        return QueryRewrite(original_query=query, rewritten_query=None, referent=None, status=RewriteStatus.PRESERVE_CONTEXT,
            reason=RewriteReason.TOPIC_SWITCH, confidence=0.0, required_message_indices=all_indices)
    active_set = set(state.active_message_indices)
    eligible = tuple(m for m in mentions if m.message_index < latest.location.index and m.message_index in active_set and messages[m.message_index].source_type is SourceType.USER)
    relevant_hints = tuple(h for h in hints if h.follow_up_message_index == latest.location.index)
    reason = RewriteReason.LOW_CONFIDENCE
    antecedent = referent = None
    confidence = 0.0
    if len(relevant_hints) == 1:
        hint = relevant_hints[0]
        source = messages[hint.antecedent_message_index]
        if hint.antecedent_message_index in active_set and source.source_type in {SourceType.USER, SourceType.TOOL, SourceType.SYSTEM}:
            antecedent, referent, confidence = source, hint.referent, hint.confidence
        else:
            reason = RewriteReason.UNSUPPORTED_ANTECEDENT
    elif len(relevant_hints) > 1:
        reason = RewriteReason.AMBIGUOUS_REFERENT
    else:
        entities = tuple(dict.fromkeys((m.text, m.kind) for m in eligible))
        # Typed mention extraction is trusted; no capitalization-based NER or
        # heuristic topic guess is represented as high confidence.
        import re
        pronoun = re.search(r"\b(it|its|this|that|he|him|his|she|her|they|them|their|those|these)\b", query, re.I)
        if len(entities) == 1 and pronoun:
            text, kind = entities[0]
            compatible = (pronoun[1].casefold() in {"he", "him", "his", "she", "her"} and kind is EntityKind.PERSON or
                pronoun[1].casefold() in {"they", "them", "their", "those", "these"} and kind is EntityKind.GROUP or
                pronoun[1].casefold() in {"it", "its", "this", "that"} and kind in {EntityKind.OBJECT, EntityKind.TOPIC, EntityKind.ORGANIZATION})
            if compatible:
                mention = max((m for m in eligible if m.text == text and m.kind is kind), key=lambda m: m.message_index)
                antecedent, referent, confidence = messages[mention.message_index], text, min(0.95, mention.confidence)
        elif len(entities) > 1:
            reason = RewriteReason.AMBIGUOUS_REFERENT
    if antecedent is None or confidence <= 0 or confidence < minimum_confidence:
        return QueryRewrite(original_query=query, rewritten_query=None, referent=None, status=RewriteStatus.PRESERVE_CONTEXT,
            reason=reason, confidence=confidence, required_message_indices=all_indices)
    # Verbatim antecedent, constraints, and original question protect numbers,
    # negation, template variables, and scope. No paraphrase changes their meaning.
    anchors = tuple(a for a in state.hard_constraints if a.text not in antecedent.text)
    constraints = "".join(f"\nConstraint: {a.text}" for a in anchors)
    rewritten = f"Referent: {referent}\nContext: {antecedent.text}{constraints}\nFollow-up: {query}"
    required = tuple(sorted({latest.location.index, antecedent.location.index} | {a.location.index for a in state.hard_constraints if a.location.kind is LocationKind.MESSAGE}))
    return QueryRewrite(original_query=query, rewritten_query=rewritten, referent=referent, status=RewriteStatus.REWRITTEN,
        reason=RewriteReason.RESOLVED_REFERENT, confidence=confidence, required_message_indices=required)
