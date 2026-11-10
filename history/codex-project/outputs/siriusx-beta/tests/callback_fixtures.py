"""Lightweight importable isolated regression fixtures. All prices are TEST DATA."""
from siriusx_optimizer import QualityStatus, SemanticCheck, SemanticSummary, evaluate_representation


class PassingEvaluator:
    def evaluate(self, original, optimized):
        return SemanticCheck(status=QualityStatus.PASS, confidence=0.99, summary=SemanticSummary.VERIFIED)


class ConfiguredSemanticEvaluator:
    def __init__(self, status, summary):
        self.status, self.summary = status, summary

    def evaluate(self, original, optimized):
        return SemanticCheck(status=self.status, confidence=0.8, summary=self.summary)


class ApprovedRequestEvaluator:
    def evaluate(self, original, optimized, strategy):
        assert 'authorization' not in original
        return evaluate_representation('identical test fixture', 'identical test fixture')


def empty_candidates(features, pricing, capabilities, policy):
    return ()


def semantic_candidates(features, pricing, capabilities, policy):
    from siriusx_optimizer.strategy_estimator import estimate_strategy, StrategyProjection
    from siriusx_optimizer import Strategy
    return (estimate_strategy(features, pricing, capabilities, policy, StrategyProjection(
        strategy=Strategy.SEMANTIC_COMPRESSION, input_tokens=features.original_input_tokens // 4,
        output_tokens=features.estimated_output_tokens, quality_confidence=1, quality_failure_probability=0)),)


def dedup_candidates(features, pricing, capabilities, policy):
    from siriusx_optimizer.strategy_estimator import estimate_strategy, StrategyProjection
    from siriusx_optimizer import Strategy
    return (estimate_strategy(features, pricing, capabilities, policy, StrategyProjection(
        strategy=Strategy.DEDUPLICATE,input_tokens=max(1,features.original_input_tokens//4),
        output_tokens=features.estimated_output_tokens,quality_confidence=1,quality_failure_probability=0)),)


def native_candidates(features, pricing, capabilities, policy):
    from siriusx_optimizer.strategy_estimator import estimate_strategy, StrategyProjection
    from siriusx_optimizer import Strategy
    return (estimate_strategy(features, pricing, capabilities, policy, StrategyProjection(
        strategy=Strategy.NATIVE_COMPACTION,input_tokens=max(1,features.original_input_tokens//4),
        output_tokens=features.estimated_output_tokens,quality_confidence=1,quality_failure_probability=0)),)


class StagedCandidates:
    def __init__(self, blocked=False): self.blocked=blocked
    def __call__(self, *args):
        if self.blocked:
            import time
            time.sleep(60)
        return semantic_candidates(*args)


class StagedCompressor:
    def __init__(self, blocked=False): self.blocked=blocked
    def compress(self,chunks):
        if self.blocked:
            import time
            time.sleep(60)
        return tuple('Source context supporting the active objective.' for _ in chunks)


class StagedEvaluator:
    def __init__(self,blocked=False): self.blocked=blocked
    def evaluate(self,original,optimized,strategy):
        if self.blocked:
            import time
            time.sleep(60)
            optimized['messages'][1]['content']='Late mutation must never escape.'
        from legacy_fixtures import ExplicitTestEvaluator
        return ExplicitTestEvaluator().evaluate(original,optimized,strategy)


def delayed_analyzer(*args, **kwargs):
    import time
    time.sleep(60)
    from siriusx_optimizer import analyze_request
    return analyze_request(*args,**kwargs)


def hanging_candidates(*args):
    import time
    time.sleep(60)
    return ()


def briefly_delayed_candidates(*args):
    import time
    time.sleep(0.01)
    return ()


def crashing_candidates(*args):
    import time
    time.sleep(0.03)
    raise RuntimeError('AUDIT_CUSTOMER_秘密_गुप्त_🔐')


from siriusx_optimizer.strategies import DeduplicateStrategy


class FaultExecutor(DeduplicateStrategy):
    def execute(self,*args):
        import time
        time.sleep(0.03)
        raise RuntimeError('AUDIT_CUSTOMER_秘密_गुप्त_🔐')


class FaultEvaluator:
    def __init__(self,fault): self.fault=fault
    def evaluate(self,*args):
        import time
        time.sleep(0.03)
        if self.fault=='evaluator_crash': raise RuntimeError('AUDIT_CUSTOMER_秘密_गुप्त_🔐')
        return evaluate_representation('50','500') if self.fault=='quality_fail' else evaluate_representation('meaning','changed')


class PrivacyExceptionExecutor(DeduplicateStrategy):
    def execute(self,*args):
        from siriusx_optimizer.gateway.security import GatewayError, GatewayCode
        raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED,403)


class PrivacyExceptionEvaluator:
    def evaluate(self,*args):
        from siriusx_optimizer.gateway.security import GatewayError, GatewayCode
        raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED,403)


def audit_route(features,pricing,caps,policy):
    from dataclasses import replace
    from siriusx_optimizer.strategy_estimator import estimate_strategy,StrategyProjection
    from siriusx_optimizer import Strategy
    return (estimate_strategy(features,pricing,caps,policy,StrategyProjection(strategy=Strategy.MODEL_ROUTE,
        input_tokens=features.original_input_tokens,output_tokens=20,quality_confidence=1,
        quality_failure_probability=0,destination_route_allowed=True),
        target_pricing=replace(pricing,model='CHEAPER',input_cost_per_million=0.01),target_capabilities=replace(caps,model='CHEAPER')),)


def other_provider_route(features,pricing,caps,policy):
    from dataclasses import replace
    from siriusx_optimizer.strategy_estimator import estimate_strategy,StrategyProjection
    from siriusx_optimizer import Strategy
    return (estimate_strategy(features,pricing,caps,policy,StrategyProjection(strategy=Strategy.MODEL_ROUTE,
        input_tokens=features.original_input_tokens,output_tokens=20,quality_confidence=1,
        quality_failure_probability=0,destination_route_allowed=True),
        target_pricing=replace(pricing,provider='OTHER',model='OTHER_MODEL',input_cost_per_million=0.01,output_cost_per_million=0.01),
        target_capabilities=replace(caps,provider='OTHER',model='OTHER_MODEL')),)
