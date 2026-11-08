"""Optional local context intelligence; no economic selection or gateway hooks."""
from .classifier import ContextAnnotations, ContextError, ContextKind, ContextOpportunities, ContextPlan, ContextUnit, build_context_plan
from .active_state import ActiveTaskState, AnchorKind, BranchAnnotation, BranchStatus, ContextAnchor, ConversationBranch, Objective, PendingDecision
from .provenance_ledger import FactAnnotation, FactConflict, LedgerEntry, LocationKind, ProvenanceLedger, SourceLocation, build_ledger
from .query_rewriter import EntityKind, EntityMention, QueryRewrite, ReferentHint, RewriteReason, RewriteStatus, rewrite_follow_up

__all__ = ["ContextAnnotations", "ContextError", "ContextKind", "ContextOpportunities", "ContextPlan", "ContextUnit", "build_context_plan",
    "ActiveTaskState", "AnchorKind", "BranchAnnotation", "BranchStatus", "ContextAnchor", "ConversationBranch", "Objective", "PendingDecision",
    "FactAnnotation", "FactConflict", "LedgerEntry", "LocationKind", "ProvenanceLedger", "SourceLocation", "build_ledger",
    "EntityKind", "EntityMention", "QueryRewrite", "ReferentHint", "RewriteReason", "RewriteStatus", "rewrite_follow_up"]
