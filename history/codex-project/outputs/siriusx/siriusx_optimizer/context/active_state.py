"""Conservative active-state extraction; exact anchors, never blanket summaries."""
from dataclasses import dataclass, field
from enum import StrEnum
import re
from uuid import UUID
from .provenance_ledger import SourceDocument, SourceLocation, LocationKind
from ..provenance import SourceType
from ..evaluation import NUMERIC, VARIABLE


class BranchStatus(StrEnum):
    ACTIVE = "ACTIVE"
    HISTORICAL = "HISTORICAL"
    RESOLVED = "RESOLVED"
    DEAD = "DEAD"


class AnchorKind(StrEnum):
    CONSTRAINT = "CONSTRAINT"
    NUMBER = "NUMBER"
    TEMPLATE = "TEMPLATE"


@dataclass(frozen=True, slots=True, kw_only=True)
class BranchAnnotation:
    """Trusted lifecycle scope; raw task_id/resolved flags never grant pruning."""
    branch_id: UUID
    message_indices: tuple[int, ...]
    status: BranchStatus
    safe_to_prune: bool = False

    def __post_init__(self):
        if type(self.branch_id) is not UUID or self.branch_id.version != 4 or type(self.status) is not BranchStatus or type(self.safe_to_prune) is not bool:
            raise ValueError("Invalid trusted branch annotation")
        if type(self.message_indices) is not tuple or not self.message_indices or len(set(self.message_indices)) != len(self.message_indices) or any(type(i) is not int or i < 0 for i in self.message_indices):
            raise ValueError("Invalid branch indices")
        if self.safe_to_prune and self.status not in {BranchStatus.RESOLVED, BranchStatus.DEAD}:
            raise ValueError("Only explicitly closed branches can be prune candidates")


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextAnchor:
    kind: AnchorKind
    location: SourceLocation
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class Objective:
    location: SourceLocation
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class PendingDecision:
    location: SourceLocation
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationBranch:
    message_indices: tuple[int, ...]
    status: BranchStatus
    pruning_authorized: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ActiveTaskState:
    objective: Objective | None
    hard_constraints: tuple[ContextAnchor, ...]
    unresolved_decisions: tuple[PendingDecision, ...]
    active_message_indices: tuple[int, ...]
    branches: tuple[ConversationBranch, ...]


TOPIC_SWITCH = re.compile(r"^\s*(?:new (?:topic|task|objective)|unrelated (?:question|topic)|switch (?:topics|to))\s*[:.!-]", re.I)
FOLLOW_UP = re.compile(r"^\s*(?:what about|how about|and\b|also\b)|\b(?:it|its|they|them|their|he|him|his|she|her|this|that|those|these)\b", re.I)
RESOLUTION = re.compile(r"^\s*(?:thanks[,! ]*)?(?:that (?:is|was) (?:done|resolved|solved)|task (?:complete|completed)|problem solved|cancel (?:that|the task)|drop (?:that|the task))[.! ]*$", re.I)
CONSTRAINT = re.compile(r"\b(?:must|shall|required|not|never|without|exclude|except|only)\b|\bno\s+\w+|\b\w+n['’]t\b", re.I)
PENDING = re.compile(r"^(?:pending decision|unresolved|decide|choose)\s*:|\b(?:should we|which (?:option|approach)|whether to)\b", re.I)


def extract_anchors(source):
    result = []
    for line in source.text.splitlines():
        if CONSTRAINT.search(line):
            result.append(ContextAnchor(kind=AnchorKind.CONSTRAINT, location=source.location, text=line))
        for match in NUMERIC.finditer(line):
            result.append(ContextAnchor(kind=AnchorKind.NUMBER, location=source.location, text=match.group()))
        for match in VARIABLE.finditer(line):
            result.append(ContextAnchor(kind=AnchorKind.TEMPLATE, location=source.location, text=match.group()))
    return tuple(result)


def build_active_state(sources: tuple[SourceDocument, ...], branches: tuple[BranchAnnotation, ...] = (),
                       resolved_decision_locations: frozenset[SourceLocation] = frozenset()) -> ActiveTaskState:
    messages = tuple(s for s in sources if s.location.kind is LocationKind.MESSAGE)
    user_messages = tuple(s for s in messages if s.source_type is SourceType.USER)
    used: set[int] = set()
    for branch in branches:
        branch.__post_init__()
        if any(i >= len(messages) or i in used for i in branch.message_indices):
            raise ValueError("Invalid or overlapping branch scope")
        used.update(branch.message_indices)
    if not user_messages:
        system_constraints = tuple(a for s in sources if s.source_type is SourceType.SYSTEM and s.location.kind is not LocationKind.TOOL_SCHEMA
            for a in extract_anchors(s) if a.kind is AnchorKind.CONSTRAINT)
        return ActiveTaskState(objective=None, hard_constraints=system_constraints, unresolved_decisions=(), active_message_indices=(),
            branches=(ConversationBranch(message_indices=tuple(s.location.index for s in messages), status=BranchStatus.HISTORICAL),) if messages else ())
    latest = user_messages[-1]
    active_annotation = next((b for b in branches if latest.location.index in b.message_indices), None)
    if active_annotation is not None and active_annotation.status is not BranchStatus.ACTIVE:
        # A last user resolution may close its task; it is not a new objective.
        if not RESOLUTION.fullmatch(latest.text):
            raise ValueError("Current task cannot be declared closed without resolution")
    if active_annotation is not None:
        active_indices = active_annotation.message_indices if active_annotation.status is BranchStatus.ACTIVE else ()
    else:
        start = 0
        for source in user_messages:
            if TOPIC_SWITCH.search(source.text):
                start = source.location.index
        # Closed scopes cannot silently contribute to a new active task.
        closed = {i for b in branches if b.status in {BranchStatus.RESOLVED, BranchStatus.DEAD} for i in b.message_indices}
        active_indices = tuple(s.location.index for s in messages if s.location.index >= start and s.location.index not in closed)
    active_set = set(active_indices)
    active_users = tuple(s for s in user_messages if s.location.index in active_set and not RESOLUTION.fullmatch(s.text))
    objective_source = next((s for s in reversed(active_users) if TOPIC_SWITCH.search(s.text) or not FOLLOW_UP.search(s.text)), None)
    if objective_source is None and active_users:
        # A dangling pronoun is not invented into a resolved objective.
        objective_source = None
    objective = Objective(location=objective_source.location, text=objective_source.text) if objective_source else None
    constraints: list[ContextAnchor] = []
    decisions: list[PendingDecision] = []
    for source in sources:
        invariant = source.source_type is SourceType.SYSTEM and source.location.kind is not LocationKind.TOOL_SCHEMA
        active_source = source.location.kind is LocationKind.MESSAGE and source.location.index in active_set
        if (invariant or active_source) and source.source_type in {SourceType.USER, SourceType.SYSTEM}:
            constraints.extend(a for a in extract_anchors(source) if a.kind is AnchorKind.CONSTRAINT)
        if active_source and source.location not in resolved_decision_locations:
            decisions.extend(PendingDecision(location=source.location, text=line) for line in source.text.splitlines() if PENDING.search(line))
    result_branches = [ConversationBranch(message_indices=b.message_indices, status=b.status, pruning_authorized=b.safe_to_prune) for b in branches]
    remaining = tuple(s.location.index for s in messages if s.location.index not in used)
    historical = tuple(i for i in remaining if i not in active_set)
    active = tuple(i for i in remaining if i in active_set)
    if historical:
        result_branches.append(ConversationBranch(message_indices=historical, status=BranchStatus.HISTORICAL))
    if active:
        inferred_status = BranchStatus.RESOLVED if RESOLUTION.fullmatch(latest.text) else BranchStatus.ACTIVE
        result_branches.append(ConversationBranch(message_indices=active, status=inferred_status))
        if inferred_status is BranchStatus.RESOLVED:
            active_indices, objective = (), None
            system_locations = {s.location for s in sources if s.source_type is SourceType.SYSTEM}
            constraints = [a for a in constraints if a.location in system_locations]
            decisions = []
    return ActiveTaskState(objective=objective, hard_constraints=tuple(constraints), unresolved_decisions=tuple(decisions),
        active_message_indices=tuple(active_indices), branches=tuple(result_branches))
