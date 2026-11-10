from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
import pytest

from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec, PluginLimits, PluginCode
from siriusx_beta.config import BetaConfig
from siriusx_beta.fixtures import CASES


@pytest.mark.parametrize('case',CASES)
def test_real_supervised_dedup_checks_metadata_only(case):
    value={'case':case,'nonce':'a'*32,'before_tokens':50000,'after_tokens':30000,'config':asdict(BetaConfig())}
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=2,plugin_execution_timeout_ms=3000)) as supervisor:
        result=supervisor.call(PluginSpec(module='siriusx_beta.worker',function='transform'),value)
        assert result.success and result.value['quality']=='PASS'
        assert result.value['native_count_binding_required'] and result.value['post_execution_repriced']
        assert set(result.value)=={'quality','reason','removed_indices','transform_ms','native_count_binding_required','post_execution_repriced'}
        assert supervisor.stats()['inflight']==0 and not supervisor.stats()['live_worker_pids']


@pytest.mark.parametrize('handler,expected',[('sleep_forever',PluginCode.EXECUTION_TIMEOUT),('crash',PluginCode.WORKER_FAILED)])
def test_frozen_worker_timeout_and_crash_recovery(handler,expected):
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=1,plugin_execution_timeout_ms=1500)) as supervisor:
        outcome=supervisor.call(PluginSpec(module='adversarial.isolation_fixtures',function=handler),{})
        assert outcome.failure.code is expected
        assert supervisor.call(PluginSpec(module='adversarial.isolation_fixtures',function='echo'),{'healthy':True}).success
        assert supervisor.stats()['inflight']==0


def test_frozen_bounded_worker_saturation():
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=1,plugin_execution_timeout_ms=1500)) as supervisor:
        spec=PluginSpec(module='adversarial.isolation_fixtures',function='sleep_forever')
        with ThreadPoolExecutor(max_workers=2) as callers:
            first=callers.submit(supervisor.call,spec,{})
            deadline=monotonic()+2
            while supervisor.stats()['inflight']!=1:
                assert monotonic()<deadline;sleep(.01)
            second=callers.submit(supervisor.call,spec,{})
            while supervisor.stats()['queued']!=1:
                assert monotonic()<deadline;sleep(.01)
            assert supervisor.call(spec,{}).failure.code is PluginCode.CAPACITY_EXHAUSTED
            first.result(3);second.result(3)
        assert supervisor.stats()['inflight']==supervisor.stats()['queued']==0
