from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import multiprocessing
from threading import Event
from time import monotonic, sleep
import pytest
from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec, PluginLimits, PluginCode, PluginType, ExecutionKind
from siriusx_optimizer.plugins.adapters import classify_execution, IsolatedCompressor


MODULE = "adversarial.isolation_fixtures"


def test_malformed_typed_result_cannot_leak_secret_exception_chain():
    import traceback
    from siriusx_optimizer.plugins.adapters import IsolatedEvaluator
    from siriusx_optimizer.plugins.supervisor import PluginExecutionError
    from siriusx_optimizer.enums import Strategy
    secret = "TEST_ONLY_SECRET_秘密_गुप्त🔐"
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as supervisor:
        evaluator = IsolatedEvaluator(supervisor, spec("echo", PluginType.EVALUATOR))
        with pytest.raises(PluginExecutionError) as caught:
            evaluator.evaluate({"status": secret}, {}, Strategy.NO_OP)
        error = caught.value
        assert error.__context__ is None and error.__cause__ is None
        assert secret not in "".join(traceback.format_exception(error))
        assert secret not in error.metadata.to_json()
        assert error.metadata.code is PluginCode.INVALID_RESULT
        assert supervisor.stats()["started"] == 1


def spec(function, kind=PluginType.EXTENSION):
    return PluginSpec(module=MODULE,function=function,plugin_type=kind)


def wait_for(predicate, timeout=3):
    deadline = monotonic()+timeout
    while not predicate():
        if monotonic() >= deadline: raise AssertionError("Metadata state did not reach expected condition")
        sleep(0.005)


@pytest.mark.parametrize("function", ["sleep_forever","cpu_forever"])
def test_hard_deadline_terminates_started_plugin_and_recovers(function):
    before = {child.pid for child in multiprocessing.active_children()}
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=500)) as supervisor:
        start = monotonic(); result = supervisor.call(spec(function),{})
        assert not result.success and result.failure.code is PluginCode.EXECUTION_TIMEOUT
        assert monotonic()-start < 1.5
        assert supervisor.stats()["started"] == 1
        assert supervisor.stats()["inflight"] == 0 and not supervisor.stats()["live_worker_pids"]
        assert supervisor.call(spec("echo"),{"safe":True}).value == {"safe":True}
        assert supervisor.stats()["started"] == 2
    assert {child.pid for child in multiprocessing.active_children()} == before


def test_all_workers_hang_and_saturation_is_bounded_then_recovers():
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=2,plugin_max_queue_depth=0,plugin_execution_timeout_ms=500)) as supervisor:
        with ThreadPoolExecutor(max_workers=2) as callers:
            tasks = [callers.submit(supervisor.call,spec("sleep_forever"),{}) for _ in range(2)]
            wait_for(lambda:supervisor.stats()["inflight"]==2)
            result = supervisor.call(spec("echo"),{})
            assert result.failure.code is PluginCode.CAPACITY_EXHAUSTED
            assert all(task.result(2).failure.code is PluginCode.EXECUTION_TIMEOUT for task in tasks)
        assert supervisor.stats()["inflight"] == 0 and not supervisor.stats()["live_worker_pids"]
        assert supervisor.call(spec("echo"),{"healthy":True}).success


def test_queued_admission_has_exact_limit_and_cancellation():
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=1,plugin_execution_timeout_ms=800)) as supervisor:
        cancelled = Event()
        with ThreadPoolExecutor(max_workers=2) as callers:
            first = callers.submit(supervisor.call,spec("sleep_forever"),{})
            wait_for(lambda:supervisor.stats()["inflight"]==1)
            second = callers.submit(supervisor.call,spec("echo"),{},cancelled=cancelled)
            wait_for(lambda:supervisor.stats()["queued"]==1)
            assert supervisor.call(spec("echo"),{}).failure.code is PluginCode.CAPACITY_EXHAUSTED
            cancelled.set()
            assert second.result(1).failure.code is PluginCode.CANCELLED
            assert first.result(2).failure.code is PluginCode.EXECUTION_TIMEOUT
        assert supervisor.stats()["queued"] == supervisor.stats()["inflight"] == 0


@pytest.mark.parametrize("function,code", [("crash",PluginCode.WORKER_FAILED),("invalid",PluginCode.INVALID_RESULT),
    ("absent",PluginCode.WORKER_FAILED)])
def test_bad_invocation_cannot_poison_next_request(function,code):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1000)) as supervisor:
        assert supervisor.call(spec(function),{}).failure.code is code
        assert supervisor.call(spec("echo"),{"next":True}).success
        assert supervisor.stats()["started"] == (1 if function == "absent" else 2)


def test_parent_cancellation_terminates_worker():
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000)) as supervisor:
        cancelled = Event()
        with ThreadPoolExecutor(max_workers=1) as caller:
            task = caller.submit(supervisor.call,spec("sleep_forever"),{},cancelled=cancelled)
            wait_for(lambda:supervisor.stats()["started"]==1)
            cancelled.set()
            assert task.result(1).failure.code is PluginCode.CANCELLED
        assert supervisor.stats()["started"] == 1 and not supervisor.stats()["live_worker_pids"]


def test_application_supervisor_shutdown_with_active_worker():
    supervisor = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000))
    with ThreadPoolExecutor(max_workers=1) as caller:
        task = caller.submit(supervisor.call,spec("sleep_forever"),{})
        wait_for(lambda:supervisor.stats()["started"]==1)
        supervisor.close()
        assert task.result(1).failure.code is PluginCode.SHUTDOWN
    assert not supervisor.stats()["live_worker_pids"]
    assert supervisor.call(spec("echo"),{}).failure.code is PluginCode.SHUTDOWN


def test_unicode_large_payload_uses_ephemeral_ipc():
    value = {"chunks":["गुप्त秘密🔐"*60000],"extension":{"count":42}}
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000)) as supervisor:
        result = supervisor.call(spec("echo"),value)
        assert result.success and result.value == value
        assert "गुप्त" not in repr(result)


@pytest.mark.parametrize("value", [object(), float("nan"), {"x":object()}, {1:"invalid key"}])
def test_serialization_failure_is_sanitized_and_does_not_spawn(value):
    with PluginSupervisor() as supervisor:
        outcome = supervisor.call(spec("echo"),value)
        assert outcome.failure.code is PluginCode.SERIALIZATION_FAILED
        assert supervisor.stats()["callbacks_started"] == 0


def test_secrets_never_leave_fixed_failure_metadata_or_logs(caplog,capsys,tmp_path):
    secret = "ONLY_SYNTHETIC_秘密_गुप्त_🔐"
    files_before = set(tmp_path.iterdir())
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as supervisor:
        outcome = supervisor.call(spec("leak_attempt"),{"secret":secret})
        assert not outcome.success
        assert secret not in outcome.failure.to_json()+repr(outcome)+caplog.text
        assert secret not in capsys.readouterr().out
        from siriusx_optimizer.plugins.supervisor import PluginExecutionError
        error = PluginExecutionError(outcome.failure)
        assert str(error) == PluginCode.WORKER_FAILED.value and secret not in repr(error)
    assert set(tmp_path.iterdir()) == files_before


def test_execution_types_are_explicit_and_unknown_sync_defaults_blocking():
    async def native(): pass
    def fast(): return 1
    assert classify_execution(native) is ExecutionKind.NATIVE_ASYNC
    assert classify_execution(fast) is ExecutionKind.BLOCKING_SYNC
    assert classify_execution(fast,trusted_local=True) is ExecutionKind.TRUSTED_FAST_SYNC
    with PluginSupervisor() as supervisor:
        assert classify_execution(IsolatedCompressor(supervisor,spec("compressor",PluginType.COMPRESSOR))) is ExecutionKind.BLOCKING_SYNC


def test_startup_workers_are_empty_bounded_and_one_shot():
    supervisor = PluginSupervisor(PluginLimits(plugin_max_concurrency=1, plugin_execution_timeout_ms=1500))
    try:
        supervisor.startup(warm_workers=2)
        initial = set(supervisor.stats()["idle_worker_pids"])
        assert len(initial) == 2 and supervisor.stats()["started"] == 0
        identity = PluginSpec(module="adversarial.legacy_callback_fixtures", function="process_identity")
        outcome = supervisor.call(identity, {})
        assert outcome.success and outcome.value["pid"] in initial
        consumed = outcome.value["pid"]
        wait_for(lambda: len(supervisor.stats()["idle_worker_pids"]) == 2 and
            supervisor.stats()["warming"] == 0)
        assert consumed not in supervisor.stats()["idle_worker_pids"]
        assert supervisor.stats()["started"] == 1
        assert supervisor.stats()["spawned"] == supervisor.stats()["reaped"] + 2
    finally:
        supervisor.close()
    stats = supervisor.stats()
    assert stats["closed"] and not stats["live_worker_pids"] and not stats["idle_worker_pids"]
    assert stats["spawned"] == stats["reaped"]


def test_100_timeout_cycles_do_not_grow_worker_count():
    before = {child.pid for child in multiprocessing.active_children()}
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=0,plugin_execution_timeout_ms=500)) as supervisor:
        supervisor.startup(warm_workers=4)
        for _ in range(105):
            outcome = supervisor.call(spec("sleep_forever"),{})
            assert outcome.failure.code is PluginCode.EXECUTION_TIMEOUT
            assert supervisor.stats()["inflight"] == 0 and not supervisor.stats()["live_worker_pids"]
            assert len(multiprocessing.active_children()) <= len(before)+5
        assert supervisor.stats()["started"] == 105
        assert supervisor.call(spec("echo"),{}).success
    assert {child.pid for child in multiprocessing.active_children()} == before


@pytest.mark.parametrize("field,value", [("plugin_max_concurrency",0),("plugin_max_concurrency",33),
    ("plugin_max_queue_depth",-1),("plugin_max_queue_depth",257),("plugin_execution_timeout_ms",float("inf")),
    ("plugin_execution_timeout_ms",-1),("plugin_max_concurrency",True)])
def test_invalid_bulkhead_configuration(field,value):
    with pytest.raises(ValueError): replace(PluginLimits(),**{field:value})
