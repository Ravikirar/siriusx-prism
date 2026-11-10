"""Same preserved corpus/ASGI safety pipeline; new evaluator, same isolation."""
import argparse
import asyncio
import ctypes
import importlib.util
import json
import logging
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(ROOT/'outputs/siriusx-beta2-dedupe-investigation'),
    str(ROOT/'outputs/siriusx-beta2-remediation'),str(ROOT/'outputs/siriusx-beta2'),str(ROOT/'outputs/siriusx-beta')]
# Static, operator-owned offline harness; never an executable request parameter.
spec = importlib.util.spec_from_file_location('preserved_offline_benchmark',ROOT/'outputs/siriusx-beta2-dedupe-investigation/benchmark.py')
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
from light_probe import ObservedSupervisor
from siriusx_optimizer.plugins import PluginSpec
from siriusx_optimizer.plugins.models import PluginLimits
from probe_common import stats


class IsolatedCandidateSupervisor(ObservedSupervisor):
    def call(self,spec,value,**kwargs):
        if (spec.module,spec.function) == ('light_probe','transform'):
            spec = PluginSpec(module='integrity_worker',function='transform')
        return super().call(spec,value,**kwargs)


class CandidateService(previous.InvestigationService):
    def __init__(self,directory,cohort,path,detailed):
        assert path == 'isolated' and detailed
        super().__init__(directory,cohort,path,detailed)
        self.supervisor.close()
        self.supervisor = IsolatedCandidateSupervisor(PluginLimits(plugin_max_concurrency=1,
            plugin_max_queue_depth=2,plugin_execution_timeout_ms=2000,max_ipc_bytes=2*1024*1024))


async def run(args):
    previous.InvestigationService = CandidateService
    previous.HERE = HERE  # New checkpoints only; old source/samples untouched.
    rows = []
    for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
        rows.extend(await previous.bench(cohort,'isolated',args.samples,
            ROOT/'work/beta2-integrity-remediation'/f'{args.label}-{cohort}-isolated',True))
        (HERE/f'{args.label}-completed-cohorts.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    summary = {}
    for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
        part = [row for row in rows if row['cohort']==cohort]
        summary[cohort] = {}
        for name in ('child_duplicate_transform_only','child_integrity_evaluation','post_transform_repricing',
                     'total_preprovider','total_preprovider_plus_telemetry','worker_lease_startup','worker_module_load_wait'):
            values = [row['timings'][name] for row in part if row['timings'].get(name) is not None]
            summary[cohort][name] = {'measured':len(values),'missing':len(part)-len(values),
                **({**stats(values),'median':median(values)} if values else {})}
    (HERE/f'{args.label}-samples.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    (HERE/f'{args.label}-summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--samples',type=int,default=100)
    parser.add_argument('--run',type=int,required=True)
    parser.add_argument('--label',required=True)
    args=parser.parse_args()
    if not 1<=args.samples<=100 or args.run not in (1,2,3) or not args.label.replace('-','').isalnum():
        raise ValueError('OFFLINE_ARGUMENT_INVALID')
    logging.disable(logging.CRITICAL)
    awake=ctypes.windll.kernel32.SetThreadExecutionState(0x80000001) if sys.platform=='win32' else 0
    try:
        asyncio.run(run(args))
    finally:
        if awake: ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
