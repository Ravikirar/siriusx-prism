"""One-shot supervised beta work. Only public fixture IDs and counts cross IPC."""
from dataclasses import replace
from time import perf_counter

from siriusx_optimizer.config import default_policy
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import Strategy
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.strategies import DeduplicateStrategy
from siriusx_optimizer.tokenization import TokenCount

from . import fixtures as f
from .config import BetaConfig


class ExactSyntheticCounter:
    def __init__(self, tokens):
        self.tokens = tokens

    def count_request(self, request, capabilities):
        return TokenCount(estimated_token_count=self.tokens, tokenizer_confidence=1, exact=True)


def transform(value):
    start = perf_counter()
    config = BetaConfig(**value['config'])
    original, removable = f.fixture(value['case'], value['nonce'])
    policy = replace(default_policy(), allow_context_pruning=False, minimum_net_saving_usd=0.000001,
                     minimum_net_saving_percent=0, max_added_latency_ms=config.maximum_added_latency_ms)
    pricing = ProviderPricing(provider='GEMINI', model=config.model,
        input_cost_per_million=float(config.input_usd_per_million),
        cached_input_cost_per_million=float(config.cached_input_usd_per_million),
        output_cost_per_million=float(config.output_usd_per_million))
    caps = ProviderCapabilities(provider='GEMINI', model=config.model, context_window=1048576,
        supports_tools=True, supports_streaming=True, supports_prompt_cache=True,
        supports_native_compaction=False, supports_vision=False, cache_minimum_tokens=1048576,
        cache_requires_exact_prefix=True)
    # RC1's structure features retain their declared heuristic confidence.
    # Do not disguise native whole-body counts as exact per-field tokens.
    context = f.context(original, pricing, caps, float(config.execution_usd_per_second))
    context = replace(context, policy=replace(context.policy, max_added_latency_ms=config.maximum_added_latency_ms))
    features, decision, policy = context.features, context.decision, context.policy
    if decision.selected_strategy is not Strategy.DEDUPLICATE:
        return {'quality': 'UNKNOWN', 'reason': 'SAVING_BELOW_THRESHOLD', 'transform_ms': (perf_counter()-start)*1000}
    result = DeduplicateStrategy().execute(original, context)
    if not result.success:
        return {'quality': 'FAIL', 'reason': 'OPTIMIZER_FAILED', 'transform_ms': (perf_counter()-start)*1000}
    try:
        evaluation = f.integrity(original, result.transformed_request, context)
    except f.p.Stop:
        return {'quality': 'FAIL', 'reason': 'QUALITY_BELOW_FLOOR', 'transform_ms': (perf_counter()-start)*1000}
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        return {'quality': 'UNKNOWN', 'reason': 'EVALUATOR_FAILED', 'transform_ms': (perf_counter()-start)*1000}
    gate = FallbackController().handle_execution(result, features, pricing, caps, policy,
        destination_route_allowed=True, evaluation=evaluation)
    accepted = gate.use_optimized and result.transformed_request == f.distinct(original)
    return {'quality': 'PASS' if accepted else 'FAIL',
        'reason': 'DEDUPLICATE_ACCEPTED' if accepted else 'QUALITY_BELOW_FLOOR',
        'removed_indices': sorted(removable) if accepted else [],
        'transform_ms': (perf_counter()-start)*1000,
        # Parent must count the exact validated projected native body AFTER
        # this quality gate, then reprice before generation dispatch.
        'native_count_binding_required': accepted,
        'post_execution_repriced': result.diagnostics.revised_economics is not None}
