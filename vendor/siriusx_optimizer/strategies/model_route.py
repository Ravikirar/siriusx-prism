"""Change only route identity after planner selection and capability checks."""
from ..enums import ReasonCode, Strategy
from ..pricing import TokenUsage, decimal_value
from ..strategy_estimator import original_cost, quote_metadata
from decimal import localcontext
from .base import BaseStrategy, matching_estimates


class ModelRouteStrategy(BaseStrategy):
    strategy = Strategy.MODEL_ROUTE

    def _strategy_preconditions(self, request, context):
        if not context.policy.allow_model_routing or not context.features.model_routing_allowed:
            return ReasonCode.POLICY_RESTRICTED
        destination = context.destination_capabilities
        pricing = context.destination_pricing
        d = context.decision
        if destination is None or (destination.provider, destination.model) != (d.target_provider, d.target_model) or (pricing.provider, pricing.model) != (destination.provider, destination.model):
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if (destination.provider, destination.model) == (context.features.provider, context.features.target_model):
            return ReasonCode.POLICY_RESTRICTED
        if request.get("stream", False) not in (True, False) or type(request.get("stream", False)) is not bool:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        messages = request["messages"]
        # Capabilities absent from the registry cannot be guessed compatible.
        if any(key in request for key in ("functions", "function_call", "audio", "modalities", "web_search_options",
                "parallel_tool_calls", "reasoning", "reasoning_effort")):
            return ReasonCode.CAPABILITY_UNAVAILABLE
        tools_required = bool(request.get("tools")) or request.get("tool_choice") is not None or any(m["role"] == "tool" or "tool_calls" in m for m in messages)
        if tools_required and not destination.supports_tools:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if context.features.image_count and not destination.supports_vision:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if request.get("stream") is True and not destination.supports_streaming:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if request.get("response_format") is not None and not context.destination_supports_structured_output:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        return self._economics(context, context.features.original_input_tokens)

    def _economics(self, context, input_tokens):
        d, p = context.decision, context.policy
        selected = matching_estimates(context)
        if not selected:
            return ReasonCode.POLICY_RESTRICTED
        baseline = original_cost(context.features, context.pricing, context.capabilities).total_cost
        # A changed provider/model does not inherit the original model's cache.
        target = quote_metadata(context.destination_pricing, context.destination_capabilities,
            TokenUsage(input_tokens=input_tokens, output_tokens=context.features.estimated_output_tokens)).total_cost
        with localcontext() as arithmetic:
            arithmetic.prec = 50
            # If normalized candidates are indistinguishable in the decision,
            # use the greatest overhead rather than guessing a cheaper one.
            overhead = max(sum(decimal_value(value, "route overhead") for value in (
                e.estimated_compressor_cost, e.estimated_infrastructure_cost_usd, e.estimated_latency_penalty_usd)) for e in selected)
            total = target + overhead
            total += decimal_value(d.quality_risk, "quality risk") * decimal_value(p.quality_failure_cost_usd, "failure cost")
            net = baseline - total
            percent = 0 if baseline == 0 else net / baseline * 100
            if net <= 0 or net < decimal_value(p.minimum_net_saving_usd, "minimum saving") or percent < decimal_value(p.minimum_net_saving_percent, "minimum percentage"):
                return ReasonCode.NET_VALUE_BELOW_MARGIN

    def _postconditions(self, request, context, count):
        return self._economics(context, count.estimated_token_count)

    def _transform(self, request, context):
        request["model"] = context.decision.target_model
        if "provider" in request:
            request["provider"] = context.decision.target_provider
        return request


from ..plugins.execution import _register_internal_type
_register_internal_type(ModelRouteStrategy)
