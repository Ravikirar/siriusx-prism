"""Public domain contracts for SiriusX Context Optimizer."""
from .version import __version__
from .config import default_policy
from .contracts import PlannerDecision, PlannerPolicy, ProviderCapabilities, ProviderPricing, RequestFeatures, StrategyEstimate
from .enums import CacheImpact, FallbackAction, PrivacyStatus, QualityStatus, ReasonCode, Strategy
from .economics import EconomicEstimate, StrategyCostInput, baseline_cost, evaluate_economics, select_best_strategy
from .pricing import ExpectedTokenCost, PricingSchedule, TokenUsage, expected_token_cost
from .provider_registry import ProviderRecord, ProviderRegistry
from .analyzer import AnalysisContext, AnalysisError, analyze_request
from .structure import StructureConfig, StructureMetadata, inspect_structure
from .tokenization import FunctionTokenCounter, HeuristicTokenCounter, TokenCount, TokenCounter
from .planner import fallback_decision, plan_request
from .strategy_estimator import StrategyProjection, estimate_strategy
from .telemetry import (InMemoryTelemetrySink, JSONLineMetadataSink, NullTelemetrySink,
    TelemetryObservation, TelemetrySink, TelemetrySinkError, build_telemetry_record)
from .telemetry_schema import (DocumentCountBucket, LatencyBucket, RatioBucket, TelemetryLabels,
    TelemetryRecord, TelemetryRejected, TokenBucket, reject_sensitive_fields)
from .evaluation import (CheckCode, EvaluationResult, SemanticCheck, SemanticEvaluator,
    SemanticSummary, evaluate_representation)
from .fallback import EvaluationGateResult, FallbackController, resolve_evaluation
from .provenance import (GroundingEvidence, ProvenanceFact, SourceType, VerificationStatus,
    provenance_preserved)

__all__ = [
    "__version__",
    "CacheImpact", "FallbackAction", "PlannerDecision", "PlannerPolicy",
    "PrivacyStatus", "ProviderCapabilities", "ProviderPricing", "QualityStatus",
    "ReasonCode", "RequestFeatures", "Strategy", "StrategyEstimate", "default_policy",
    "EconomicEstimate", "ExpectedTokenCost", "PricingSchedule", "ProviderRecord",
    "ProviderRegistry", "StrategyCostInput", "TokenUsage", "baseline_cost",
    "evaluate_economics", "expected_token_cost", "select_best_strategy",
    "AnalysisContext", "AnalysisError", "analyze_request", "StructureConfig",
    "StructureMetadata", "inspect_structure", "FunctionTokenCounter",
    "HeuristicTokenCounter", "TokenCount", "TokenCounter",
    "fallback_decision", "plan_request", "StrategyProjection", "estimate_strategy",
    "InMemoryTelemetrySink", "JSONLineMetadataSink", "NullTelemetrySink", "TelemetryObservation",
    "TelemetrySink", "TelemetrySinkError", "build_telemetry_record", "DocumentCountBucket",
    "LatencyBucket", "RatioBucket", "TelemetryLabels", "TelemetryRecord", "TelemetryRejected",
    "TokenBucket", "reject_sensitive_fields",
    "CheckCode", "EvaluationResult", "SemanticCheck", "SemanticEvaluator", "SemanticSummary",
    "evaluate_representation", "EvaluationGateResult", "resolve_evaluation", "GroundingEvidence",
    "ProvenanceFact", "SourceType", "VerificationStatus", "provenance_preserved",
    "FallbackController",
]
