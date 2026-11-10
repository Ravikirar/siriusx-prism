"""Importable TEST DATA handlers. Invoked only by local supervised workers."""
import logging
import os
import time


def sleep_forever(value):
    while True:
        time.sleep(60)


def cpu_forever(value):
    while True:
        pass


def crash(value):
    os._exit(73)


def echo(value):
    return value


def invalid(value):
    return object()


def leak_attempt(value):
    print(value)
    logging.critical("%s", value)
    raise RuntimeError(str(value))


def compressor(value):
    return {"chunks":["Source context supporting the active objective." for chunk in value["chunks"]],
        "observation":{"compressor_cost_usd":0}}


def candidate(value):
    from siriusx_optimizer.contracts import RequestFeatures, ProviderPricing, ProviderCapabilities, PlannerPolicy
    from siriusx_optimizer.strategy_estimator import estimate_strategy, StrategyProjection
    from siriusx_optimizer.enums import Strategy
    f,p,c,policy = (kind.from_dict(value[key]) for kind,key in ((RequestFeatures,"features"), (ProviderPricing,"pricing"),
        (ProviderCapabilities,"capabilities"), (PlannerPolicy,"policy")))
    return [estimate_strategy(f,p,c,policy,StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION,
        input_tokens=f.original_input_tokens//4,output_tokens=f.estimated_output_tokens,
        quality_confidence=1,quality_failure_probability=0)).to_dict()]


def evaluator(value):
    from siriusx_optimizer.evaluation import evaluate_representation, SemanticCheck, SemanticSummary
    from siriusx_optimizer.enums import QualityStatus
    def text(request):
        return "\n".join([m["content"] for m in request["messages"] if type(m["content"]) is str] +
            [doc["content"] for doc in request.get("retrieved_documents",[])])
    class Words:
        def evaluate(self,before,after):
            same = set(before.split()) == set(after.split())
            return SemanticCheck(status=QualityStatus.PASS if same else QualityStatus.FAIL,
                confidence=1,summary=SemanticSummary.VERIFIED if same else SemanticSummary.MISMATCH)
    return evaluate_representation(text(value["original"]),text(value["optimized"]),semantic_evaluator=Words()).to_dict()


def delayed_echo(value):
    time.sleep(value.get("delay",0))
    return value
