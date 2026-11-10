"""External measurement wrapper around unchanged isolated synthetic worker."""
from stage_meter import StageMeter


def transform(value):
    import siriusx_beta2.worker as worker
    import siriusx_optimizer.analyzer as analyzer
    import siriusx_optimizer.structure as structure
    import siriusx_optimizer.strategies.base as base
    meter=StageMeter();originals=[]
    items=[(worker.f,'context','request_analysis'),(analyzer,'inspect_structure','request_analysis'),
           (structure,'invoke_method','token_counting'),
           (structure,'_json_count','serialization_deserialization'),
           (worker.f,'distinct','duplicate_detection'),(worker.f,'integrity','integrity_evaluation'),
           (worker.f,'plan_request','planner'),(base,'clone_payload','object_copying'),
           (worker.DeduplicateStrategy,'execute','strategy_execution')]
    for obj,name,tag in items:
        old=getattr(obj,name);originals.append((obj,name,old))
        def wrap(operation,label):
            def call(*args,**kwargs):
                with meter.span(label):
                    return operation(*args,**kwargs)
            return call
        setattr(obj,name,wrap(old,tag))
    try:
        with meter.span('worker_total'):
            result=worker.transform(value)
        result=dict(result);result['offline_stage_profile']=meter.metadata()
        return result
    finally:
        for obj,name,old in reversed(originals):
            setattr(obj,name,old)
