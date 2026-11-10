from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import ast
import multiprocessing
import os
from pathlib import Path
import subprocess
from threading import Event, enumerate as threads
from time import monotonic, sleep
import pytest
from siriusx_optimizer.plugins import PluginCode, PluginLimits, PluginSupervisor, PluginExecutionError
from siriusx_optimizer.plugins.execution import invoke_callback, invoke_method, execution_scope, _register_internal_type
from siriusx_optimizer.plugins.registration import register_method, CallbackKind, ExecutionClass
from .legacy_callback_fixtures import Stateful, Unsupported, HostileDescriptor

MODULE = 'adversarial.legacy_callback_fixtures'


def call(service, name, value=None):
    with execution_scope(service):
        try:
            return invoke_callback(MODULE + ':' + name, value)
        except PluginExecutionError as error:
            return error.metadata


def wait(predicate):
    deadline = monotonic() + 4
    while not predicate():
        assert monotonic() < deadline, 'Expected metadata transition timed out'
        sleep(0.005)


@pytest.mark.parametrize('name', ['sleep_forever', 'cpu_forever'])
def test_legacy_hard_timeout_reaps_and_recovers(name):
    before = {p.pid for p in multiprocessing.active_children()}
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=600)) as service:
        assert call(service, name).code is PluginCode.EXECUTION_TIMEOUT
        assert service.stats()['callbacks_started'] == 1
        assert not service.stats()['live_worker_pids'] and len(service.stats()['idle_worker_pids']) <= 2
        assert call(service, 'echo', {'healthy': True}) == {'healthy': True}
    assert {p.pid for p in multiprocessing.active_children()} == before


def test_legacy_queue_saturation_is_bounded_and_recovers():
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=2, plugin_max_queue_depth=1, plugin_execution_timeout_ms=1200)) as service:
        with ThreadPoolExecutor(max_workers=3) as pool:
            hangs = [pool.submit(call, service, 'sleep_forever') for _ in range(2)]
            wait(lambda: service.stats()['inflight'] == 2)
            queued = pool.submit(call, service, 'echo', None)
            wait(lambda: service.stats()['queued'] == 1)
            assert call(service, 'echo').code is PluginCode.CALLBACK_CAPACITY_EXHAUSTED
            assert all(f.result(4).code is PluginCode.EXECUTION_TIMEOUT for f in hangs)
            queued.result(4)
        assert service.stats()['queued'] == service.stats()['inflight'] == 0
        assert service.stats()['callbacks_started'] >= 2
        assert call(service, 'echo', 42) == 42


@pytest.mark.parametrize('kind', ['lambda', 'nested', 'closure', 'bound', 'descriptor'])
def test_unisolatable_callbacks_never_execute_in_parent(kind):
    reached = []
    def nested(value):
        reached.append(value)
    target = lambda value: reached.append(value)
    if kind == 'nested': target = nested
    if kind == 'closure':
        secret = 'SYNTHETIC_SECRET'
        def closure(value):
            reached.append(secret)
        target = closure
    with PluginSupervisor() as service, execution_scope(service):
        with pytest.raises(PluginExecutionError) as caught:
            if kind in {'bound','descriptor'}:
                invoke_method(Unsupported() if kind == 'bound' else HostileDescriptor(), 'count', 'abc')
            else:
                invoke_callback(target, 'abc')
        assert caught.value.metadata.code is PluginCode.CALLBACK_NOT_ISOLATABLE
        assert reached == [] and service.stats()['callbacks_started'] == 0


def test_top_level_reference_and_plain_state_run_only_in_worker():
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as service, execution_scope(service):
        identity = invoke_callback(MODULE + ':process_identity', 'unused')
        assert identity['pid'] != os.getpid() and identity['name'] == 'siriusx-plugin-worker'
        counter = Stateful()
        registration = register_method(counter, 'count', CallbackKind.TEXT_COUNTER)
        assert registration.execution_class is ExecutionClass.SYNC_EXTERNAL
        assert registration.isolation_compatible
        assert invoke_callback(registration, 'नमस्ते🌍') == len('नमस्ते🌍')
        assert counter.calls == 1
        assert set(registration.metadata()) == {'callback_id','callback_kind','execution_class','isolation_compatible','configured_timeout_ms'}


@pytest.mark.parametrize('name,code', [('crash',PluginCode.WORKER_FAILED),('malformed',PluginCode.INVALID_RESULT)])
def test_crash_and_bad_result_do_not_poison_capacity(name, code):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as service:
        assert call(service, name).code is code
        assert call(service, 'echo', 'healthy') == 'healthy'
        assert service.stats()['callbacks_started'] == 2


def test_bounded_preparation_no_custom_serializer_or_spawn():
    class Hostile:
        def to_dict(self):
            pytest.fail('Custom serializer executed')
        def __repr__(self):
            pytest.fail('Custom repr executed')
    with PluginSupervisor() as service:
        assert call(service,'echo',Hostile()).code is PluginCode.CALLBACK_NOT_ISOLATABLE
        assert service.stats()['callbacks_started'] == 0
    with PluginSupervisor(PluginLimits(callback_prepare_timeout_ms=0.001)) as service:
        assert call(service,'echo',list(range(20000))).code is PluginCode.CALLBACK_PREPARATION_TIMEOUT
        assert service.stats()['inflight'] == 0 and service.stats()['callbacks_started'] == 0
        service.limits = replace(service.limits, callback_prepare_timeout_ms=100)
        assert call(service,'echo',None) is None


@pytest.mark.parametrize('action',['cancel','shutdown'])
def test_legacy_cancellation_and_shutdown_reap(action):
    service = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000))
    cancelled = Event()
    from siriusx_optimizer.plugins.models import PluginSpec
    spec = PluginSpec(module='siriusx_optimizer.plugins.legacy_worker',function='execute')
    envelope={'module':MODULE,'function':'sleep_forever','args':(None,), 'kwargs':{},'bind_instance':False,'instance_state':None}
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            task=pool.submit(service.call,spec,envelope,legacy=True,cancelled=cancelled)
            wait(lambda:service.stats()['callbacks_started']==1)
            if action=='cancel': cancelled.set()
            else: service.close()
            assert task.result(2).failure.code is (PluginCode.CANCELLED if action=='cancel' else PluginCode.SHUTDOWN)
        service.close()
        assert service.stats()['spawned']==service.stats()['reaped'] and not service.stats()['live_worker_pids']
    finally:
        service.close()


def test_privacy_blocked_never_invokes_hanging_legacy(adversarial_gateway,audit_payload):
    from siriusx_optimizer.gateway.security import SecurityPolicy, GatewayError
    from siriusx_optimizer import PrivacyStatus
    _,pipeline,sent=adversarial_gateway(security=SecurityPolicy(privacy_status=PrivacyStatus.BLOCKED),candidates=MODULE+':sleep_forever')
    import json
    with pytest.raises(GatewayError) as caught:
        pipeline.prepare(audit_payload,json.dumps(audit_payload).encode())
    assert caught.value.status_code==403 and not sent
    assert pipeline.callback_supervisor.stats()['spawned']==0
    pipeline.shutdown_plugins()


def test_secrets_absent_from_logs_failures_command_line_and_files(caplog,capsys,tmp_path):
    secret='TEST_ONLY_秘密_गुप्त🔐'
    files=set(tmp_path.iterdir())
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as service:
        result=call(service,'leak',secret)
        assert result.code is PluginCode.WORKER_FAILED
        assert secret not in result.to_json()+str(PluginExecutionError(result))+caplog.text+capsys.readouterr().out
        with ThreadPoolExecutor(max_workers=1) as pool:
            task=pool.submit(call,service,'sleep_forever',secret)
            wait(lambda:service.stats()['callbacks_started']==2)
            pid=service.stats()['live_worker_pids'][0]
            if os.name=='nt':
                # Read only the single owned worker's command line.
                result=subprocess.run(['powershell','-NoProfile','-Command',f'(Get-CimInstance Win32_Process -Filter "ProcessId={pid}").CommandLine'],capture_output=True,text=True,timeout=4)
                assert secret not in result.stdout and 'siriusx-plugin-worker' not in result.stdout
            else:
                assert secret.encode() not in Path(f'/proc/{pid}/cmdline').read_bytes()
            task.result(4)
    assert files==set(tmp_path.iterdir())


def test_105_legacy_timeouts_bound_threads_processes_and_recover():
    before={p.pid for p in multiprocessing.active_children()}
    thread_before=len(threads())
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1,plugin_max_queue_depth=0,plugin_execution_timeout_ms=500)) as service:
        service.startup(warm_workers=4)
        for _ in range(105):
            assert call(service,'sleep_forever').code is PluginCode.EXECUTION_TIMEOUT
            assert not service.stats()['live_worker_pids'] and service.stats()['inflight']==0
            assert len(threads()) <= thread_before+4
            # A single empty replacement is retained while the consumed
            # one-shot worker is reaped. Total workers remain bounded.
            assert len(service.stats()['idle_worker_pids']) <= 4
            assert len(multiprocessing.active_children()) <= len(before)+5
        assert service.stats()['callbacks_started']==105
        assert call(service,'echo',{'next':True})=={'next':True}
    assert len(threads()) <= thread_before+1


def test_no_unknown_trust_registration_or_mutable_internal_dispatch():
    class Unknown:
        def count(self,text): pytest.fail('Unknown class ran directly')
    with pytest.raises(ValueError): _register_internal_type(Unknown)
    from siriusx_optimizer.tokenization import HeuristicTokenCounter
    counter=HeuristicTokenCounter()
    # Class snapshot dispatch also protects known instances from callback overrides.
    original=HeuristicTokenCounter.count
    try:
        HeuristicTokenCounter.count=lambda self,text: pytest.fail('Mutated internal handler ran')
        with pytest.raises(PluginExecutionError) as caught:
            invoke_method(counter,'count','hello')
        assert caught.value.metadata.code is PluginCode.CALLBACK_NOT_ISOLATABLE
    finally: HeuristicTokenCounter.count=original


@pytest.mark.parametrize('name', ['privacy_stop', 'route_stop'])
def test_explicit_isolated_routing_denials_remain_terminal(name):
    from siriusx_optimizer.gateway.security import GatewayError
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as service, execution_scope(service):
        with pytest.raises(GatewayError) as caught:
            invoke_callback(MODULE+':'+name, None)
        assert caught.value.status_code == 403
        assert service.stats()['callbacks_started'] == 1


def test_architecture_no_direct_custom_calls_or_new_thread_bypass():
    root=Path(__file__).parents[2]/'siriusx_optimizer'
    banned_attributes={'compress','compact','field_order','count_request'}
    allowed_files={'plugins/legacy_worker.py','plugins/adapters.py'}
    for file in root.rglob('*.py'):
        relative=file.relative_to(root).as_posix()
        tree=ast.parse(file.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                if node.func.attr in banned_attributes:
                    assert relative in allowed_files, (relative,node.lineno,node.func.attr)
                if node.func.attr in {'run_in_executor','to_thread'}:
                    pytest.fail('Unapproved external thread path: '+relative)
                if node.func.attr=='run_sync':
                    assert relative=='gateway/app.py' and isinstance(node.args[0],ast.Name) and node.args[0].id=='invoke_method'
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='ThreadPoolExecutor':
                assert relative=='gateway/budgets.py'
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'callback','compressor','evaluator','handler','candidates'}:
                assert relative in allowed_files, (relative,node.lineno)
    supervisor=ast.parse((root/'plugins'/'supervisor.py').read_text(encoding='utf-8'))
    supervisor_class=next(node for node in supervisor.body if isinstance(node,ast.ClassDef) and node.name=='PluginSupervisor')
    call_method=next(node for node in supervisor_class.body if isinstance(node,ast.FunctionDef) and node.name=='call')
    assert not any(isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and
        node.func.attr=='start' and isinstance(node.func.value,ast.Name) and node.func.value.id=='process'
        for node in ast.walk(call_method)), 'Process.start must stay outside request execution'
