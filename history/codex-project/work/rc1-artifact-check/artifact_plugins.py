"""Importable SYNTHETIC test callbacks. Never included in RC archives/image."""
import os
import time
from siriusx_optimizer import Strategy
from siriusx_optimizer.evaluation import evaluate_representation
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy


def echo(value):
    return value


def sleep_forever(value):
    while True:
        time.sleep(1)


def crash(value):
    os._exit(19)


def dedup_candidates(features, price, caps, policy):
    return (estimate_strategy(features, price, caps, policy, StrategyProjection(strategy=Strategy.DEDUPLICATE,
        input_tokens=max(1, features.original_input_tokens // 2), output_tokens=features.estimated_output_tokens,
        cacheable_input_tokens=features.stable_prefix_tokens,
        cache_hit_probability=features.estimated_cache_hit_probability, quality_failure_probability=0, quality_confidence=1)),)


def optimizer_crash(features, price, caps, policy):
    raise RuntimeError("ARTIFACT_TEST_ONLY_SECRET")


def sleep_candidates(features, price, caps, policy):
    while True:
        time.sleep(1)


def negative_candidates(features, price, caps, policy):
    return (estimate_strategy(features, price, caps, policy, StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION,
        input_tokens=1, output_tokens=features.estimated_output_tokens, compressor_cost_usd=1000,
        quality_failure_probability=0, quality_confidence=1)),)


class PassEvaluator:
    def evaluate(self, original, optimized, strategy):
        return evaluate_representation("unchanged", "unchanged")


class FailEvaluator:
    def evaluate(self, original, optimized, strategy):
        return evaluate_representation("must preserve 50", "may replace 500")


class SlowFailEvaluator:
    def evaluate(self, original, optimized, strategy):
        time.sleep(0.3)
        return evaluate_representation("must preserve 50", "may replace 500")


class CrashEvaluator:
    def evaluate(self, original, optimized, strategy):
        raise RuntimeError("ARTIFACT_TEST_ONLY_SECRET")
