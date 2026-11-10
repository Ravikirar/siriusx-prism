"""Measurement adapter only; executes unchanged beta.1 worker in isolation."""
from meter import Meter,patched


def transform(value):
    import siriusx_beta.worker as worker
    import siriusx_beta.fixtures as fixture
    import siriusx_optimizer.analyzer as analyzer
    import siriusx_optimizer.strategies.base as base
    from siriusx_optimizer.tokenization import HeuristicTokenCounter
    meter=Meter()
    items=[(fixture,'analyze_request','analysis'),(fixture,'inspect_structure','structure'),
           (analyzer,'inspect_structure','structure'),(base,'inspect_structure','structure'),
           (fixture,'plan_request','planner'),(fixture,'estimate_strategy','economic_estimator'),
           (fixture,'integrity','quality'),(fixture,'verify_transform','quality'),
           (fixture,'validate_tool_transform','quality'),(fixture,'evaluate_representation','quality'),
           (fixture,'distinct','duplicate_scan'),(fixture,'clone_payload','serialization'),
           (HeuristicTokenCounter,'count','tokenization')]
    with patched(meter,items):
        with meter.span('worker_other_local'):
            result=worker.transform(value)
    return {**result,'offline_benchmark':meter.metadata()}
