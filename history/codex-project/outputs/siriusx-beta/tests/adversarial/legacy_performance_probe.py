"""Hardware-dependent TEST DATA measurements, no timing assertions or raw output."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter, monotonic, sleep
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[1])]
from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec, PluginLimits, PluginExecutionError, PluginCode
from siriusx_optimizer.plugins.execution import invoke_callback, invoke_method, execution_scope
from siriusx_optimizer.plugins.registration import register_callback
from siriusx_optimizer.tokenization import HeuristicTokenCounter


def measure(operation, count):
    durations=[]
    for _ in range(count):
        started=perf_counter(); operation(); durations.append((perf_counter()-started)*1000)
    return {'samples':count,'median_ms':round(median(durations),3),'max_ms':round(max(durations),3)}


def main():
    prefix='adversarial.legacy_callback_fixtures:'
    counter=HeuristicTokenCounter()
    results={'trusted_internal':measure(lambda:invoke_method(counter,'count','TEST DATA '*50),1000),
        'compatibility_registration':measure(lambda:register_callback(prefix+'echo'),1000)}
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=0,plugin_execution_timeout_ms=1000)) as service:
        spec=PluginSpec(module='adversarial.legacy_callback_fixtures',function='echo')
        results['isolated_plugin']=measure(lambda:service.invoke(spec,{'count':42}),10)
        with execution_scope(service):
            results['isolated_legacy']=measure(lambda:invoke_callback(prefix+'echo',{'count':42}),10)
            def timed():
                try: invoke_callback(prefix+'sleep_forever',None)
                except PluginExecutionError as error: assert error.metadata.code is PluginCode.EXECUTION_TIMEOUT
                else: raise AssertionError('Hang completed')
            results['timeout']=measure(timed,3)
        def hang():
            with execution_scope(service):
                timed()
        with ThreadPoolExecutor(max_workers=1) as pool:
            task=pool.submit(hang)
            deadline=monotonic()+4
            while service.stats()['inflight']!=1:
                assert monotonic()<deadline; sleep(0.005)
            with execution_scope(service):
                def saturated():
                    try: invoke_callback(prefix+'echo',None)
                    except PluginExecutionError as error: assert error.metadata.code is PluginCode.CALLBACK_CAPACITY_EXHAUSTED
                    else: raise AssertionError('Capacity was not bounded')
                results['saturation']=measure(saturated,100)
            task.result(4)
        with execution_scope(service): assert invoke_callback(prefix+'echo',42)==42
        results['recovery']={key:value for key,value in service.stats().items() if key in {'spawned','reaped','inflight','queued','callbacks_started'}}
        results['recovery']['live_workers']=len(service.stats()['live_worker_pids'])
    print(json.dumps(results,sort_keys=True))


if __name__=='__main__': main()
