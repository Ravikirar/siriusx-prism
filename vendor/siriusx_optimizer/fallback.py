"""Metadata-only execution gate using the existing frozen fallback semantics."""
from dataclasses import dataclass
from .contracts import Contract, PlannerDecision, PlannerPolicy, ProviderCapabilities, ProviderPricing, RequestFeatures
from .enums import FallbackAction, PrivacyStatus, QualityStatus, ReasonCode, Strategy
from .evaluation import CheckCode, EvaluationResult
from .planner import fallback_decision


@dataclass(frozen=True, slots=True, kw_only=True)
class EvaluationGateResult(Contract):
    use_optimized: bool
    fallback_action: FallbackAction
    reason_code: ReasonCode | None
    fallback_decision: PlannerDecision | None

    def __post_init__(self):
        Contract.__post_init__(self)
        if self.use_optimized:
            if self.fallback_action is not FallbackAction.NONE or self.reason_code is not None or self.fallback_decision is not None:
                raise ValueError("Accepted evaluation cannot specify fallback")
        elif self.fallback_decision is None or self.fallback_action is not self.fallback_decision.fallback_action or self.reason_code is not self.fallback_decision.reason_code:
            raise ValueError("Rejected evaluation requires a matching fallback")


def resolve_evaluation(result: EvaluationResult, features: RequestFeatures, pricing: ProviderPricing,
        capabilities: ProviderCapabilities, policy: PlannerPolicy, *, destination_route_allowed: bool) -> EvaluationGateResult:
    """Recheck CURRENT route privacy before use or raw fallback; never send content.

    WARN/UNKNOWN and below-floor confidence also withhold optimization. A plugin
    failure follows EVALUATOR_FAILED. Caller must freshly establish destination
    permission; it cannot be inferred from the earlier planning decision.
    """
    if any(type(v) is not t for v, t in ((result, EvaluationResult), (features, RequestFeatures),
            (pricing, ProviderPricing), (capabilities, ProviderCapabilities), (policy, PlannerPolicy))) or type(destination_route_allowed) is not bool:
        raise ValueError("Typed evaluation and route metadata required")
    result.__post_init__()
    reason = None
    if features.privacy_status is not PrivacyStatus.ALLOWED:
        reason = ReasonCode.PRIVACY_POLICY_BLOCKED
    elif not destination_route_allowed or not features.original_route_allowed:
        reason = ReasonCode.PROVIDER_ROUTE_FORBIDDEN
    elif CheckCode.EVALUATOR_ERROR in result.failed_checks:
        reason = ReasonCode.EVALUATOR_FAILED
    elif result.status is not QualityStatus.PASS or result.confidence is None or result.confidence < policy.minimum_quality_confidence:
        reason = ReasonCode.QUALITY_BELOW_FLOOR
    if reason is None:
        return EvaluationGateResult(use_optimized=True, fallback_action=FallbackAction.NONE, reason_code=None, fallback_decision=None)
    decision = fallback_decision(features, pricing, capabilities, policy, reason)
    return EvaluationGateResult(use_optimized=False, fallback_action=decision.fallback_action, reason_code=decision.reason_code, fallback_decision=decision)


class FallbackController:
    """Resolve execution failure or evaluated success; never inspect raw output.

    Completion is not permission to send. Successful transformations require a
    separately supplied evaluation of that exact output. No evaluator supplied
    means UNKNOWN, which withholds optimization. This controller sends nothing.
    """
    def handle_execution(self, result, features: RequestFeatures, pricing: ProviderPricing,
            capabilities: ProviderCapabilities, policy: PlannerPolicy, *, destination_route_allowed: bool,
            evaluation: EvaluationResult | None = None) -> EvaluationGateResult:
        from .strategies.base import StrategyExecutionResult
        from .evaluation import SemanticCheck, SemanticSummary
        if type(result) is not StrategyExecutionResult or type(destination_route_allowed) is not bool:
            raise ValueError("Typed execution and current route metadata required")
        result.__post_init__()
        revised = result.diagnostics.revised_economics
        if result.success and result.diagnostics.strategy is not Strategy.NO_OP and (revised is None or not revised.eligible):
            decision = fallback_decision(features, pricing, capabilities, policy,
                ReasonCode.OPTIMIZER_FAILED if destination_route_allowed else ReasonCode.PROVIDER_ROUTE_FORBIDDEN)
            return EvaluationGateResult(use_optimized=False, fallback_action=decision.fallback_action,
                reason_code=decision.reason_code, fallback_decision=decision)
        if not result.success:
            reason = result.diagnostics.failure_reason
            if not destination_route_allowed:
                reason = ReasonCode.PROVIDER_ROUTE_FORBIDDEN
            if reason not in {ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN,
                    ReasonCode.OPTIMIZER_FAILED, ReasonCode.COMPRESSOR_FAILED, ReasonCode.EVALUATOR_FAILED, ReasonCode.QUALITY_BELOW_FLOOR}:
                reason = ReasonCode.OPTIMIZER_FAILED
            decision = fallback_decision(features, pricing, capabilities, policy, reason)
            return EvaluationGateResult(use_optimized=False, fallback_action=decision.fallback_action,
                reason_code=decision.reason_code, fallback_decision=decision)
        if evaluation is None:
            evaluation = EvaluationResult(status=QualityStatus.UNKNOWN, confidence=None, failed_checks=(),
                protected_anchor_integrity=QualityStatus.UNKNOWN, constraint_integrity=QualityStatus.UNKNOWN,
                numerical_integrity=QualityStatus.UNKNOWN, structured_output_integrity=QualityStatus.UNKNOWN,
                provenance_integrity=QualityStatus.UNKNOWN, semantic_check=SemanticCheck(status=QualityStatus.UNKNOWN,
                    confidence=None, summary=SemanticSummary.NOT_RUN), evaluator_latency_ms=0.0)
        return resolve_evaluation(evaluation, features, pricing, capabilities, policy,
            destination_route_allowed=destination_route_allowed)
