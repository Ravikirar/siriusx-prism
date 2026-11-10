"""Inspect a request during one call; return only RequestFeatures metadata."""
from __future__ import annotations

from typing import cast

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from .contracts import Contract, PlannerPolicy, ProviderCapabilities, RequestFeatures
from .enums import PrivacyStatus
from .structure import StructureConfig, _boolean, inspect_structure
from .tokenization import HeuristicTokenCounter, TokenCounter


class AnalysisError(ValueError):
    """Sanitized error: contains no raw request or tokenizer exception text."""


@dataclass(frozen=True, slots=True, kw_only=True)
class AnalysisContext(Contract):
    """Trusted adapter/policy metadata; never read privacy permission from payload."""
    privacy_status: PrivacyStatus = PrivacyStatus.UNKNOWN
    original_route_allowed: bool = False
    estimated_output_tokens: int = 0
    target_latency_ms: float = 1000.0
    estimated_cache_hit_probability: float = 0.0
    high_stakes: bool = False
    user_bypass: bool = False


def _analyze(request: dict[str, Any], capabilities: ProviderCapabilities, policy: PlannerPolicy,
             counter: TokenCounter, context: AnalysisContext, config: StructureConfig) -> RequestFeatures:
    if not isinstance(capabilities, ProviderCapabilities) or not isinstance(policy, PlannerPolicy) or not isinstance(context, AnalysisContext) or not isinstance(config, StructureConfig):
        raise TypeError("Typed analyzer configuration required")
    if not isinstance(request, dict):
        raise TypeError("Request object required")
    if "model" in request and request["model"] != capabilities.model:
        raise ValueError("Request model does not match trusted capabilities")
    options = request.get("optimization", {})
    if not isinstance(options, dict):
        raise ValueError("Invalid optimization options")
    requested_high_stakes = _boolean(options, "high_stakes")
    requested_bypass = _boolean(options, "bypass")
    high_stakes = context.high_stakes or requested_high_stakes
    bypass = context.user_bypass or requested_bypass
    semantic_requested = _boolean(options, "allow_semantic_compression")
    routing_requested = _boolean(options, "allow_model_routing")
    metadata = inspect_structure(request, counter, config)
    cache_eligible = (capabilities.supports_prompt_cache and metadata.stable_prefix_reusable
        and metadata.stable_tokens >= capabilities.cache_minimum_tokens)
    permitted = context.privacy_status is PrivacyStatus.ALLOWED and not bypass
    return RequestFeatures(request_id=uuid4(), provider=capabilities.provider, target_model=capabilities.model,
        original_input_tokens=metadata.input_tokens, estimated_output_tokens=context.estimated_output_tokens,
        stable_prefix_tokens=metadata.stable_tokens, dynamic_tokens=metadata.dynamic_tokens,
        retrieved_document_count=metadata.retrieved_document_count, duplicate_token_estimate=metadata.duplicate_tokens,
        low_relevance_token_estimate=metadata.low_relevance_tokens, tool_schema_tokens=metadata.tool_schema_tokens,
        image_count=metadata.image_count, cache_eligible=cache_eligible,
        estimated_cache_hit_probability=context.estimated_cache_hit_probability if cache_eligible else 0.0,
        native_compaction_available=capabilities.supports_native_compaction,
        target_latency_ms=context.target_latency_ms,
        semantic_compression_allowed=permitted and semantic_requested and policy.allow_semantic_compression,
        model_routing_allowed=permitted and routing_requested and policy.allow_model_routing,
        privacy_status=context.privacy_status, original_route_allowed=context.original_route_allowed,
        high_stakes=high_stakes, user_bypass=bypass, chat_turn_count=metadata.chat_turn_count,
        tokenizer_confidence=metadata.tokenizer_confidence, tokenizer_exact=metadata.tokenizer_exact,
        stable_prefix_reusable=metadata.stable_prefix_reusable)


def analyze_request(request: dict[str, Any], *, capabilities: ProviderCapabilities,
                    policy: PlannerPolicy, token_counter: TokenCounter | None = None,
                    context: AnalysisContext = AnalysisContext(),
                    structure_config: StructureConfig = StructureConfig()) -> RequestFeatures:
    """No caching, logging, hashing, embeddings, persistence, or content rewriting.

    Tokenizer plugins are trusted local code and must not retain their inputs.
    An error rejects analysis and never implies raw-forward permission.
    """
    failed = False
    result = None
    try:
        result = _analyze(request, capabilities, policy,
            token_counter if token_counter is not None else HeuristicTokenCounter(), context, structure_config)
    except Exception:
        failed = True
    if failed:
        # Raise outside the exception handler: no secret-bearing chained exception
        # or internal raw-content stack frames are retained in the public error.
        del request, token_counter
        raise AnalysisError("Request analysis failed; validate payload and local tokenizer configuration")
    return cast(RequestFeatures, result)
