"""Conservative example defaults; customers must calibrate them with evaluation."""
from .contracts import PlannerPolicy


def default_policy() -> PlannerPolicy:
    return PlannerPolicy(
        minimum_quality_confidence=0.99,
        minimum_net_saving_usd=0.001,
        minimum_net_saving_percent=1.0,
        max_added_latency_ms=100.0,
        quality_failure_cost_usd=1.0,
        allow_semantic_compression=False,
        allow_model_routing=False,
        allow_native_compaction=False,
        fail_open_on_optimizer_error=True,
        raw_fallback_allowed=True,
    )
