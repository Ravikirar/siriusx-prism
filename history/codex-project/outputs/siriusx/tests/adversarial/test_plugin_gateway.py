from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
import subprocess
from threading import Event
from time import monotonic
import anyio
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import PrivacyStatus
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits, PluginCode, PluginType
from siriusx_optimizer.plugins.adapters import IsolatedCompressor, IsolatedEvaluator, IsolatedCandidateSource
from siriusx_optimizer.strategies import SemanticCompressionStrategy, ChunkPermissions
from siriusx_optimizer.gateway.budgets import ExecutionBudgets
from siriusx_optimizer.gateway.security import SecurityPolicy, GatewayError
from .conftest import AUDIT_AUTH
from .test_known_blockers import ExplicitTestEvaluator
from .test_plugin_isolation import spec, wait_for

def pipeline_case(adversarial_gateway, supervisor, function='sleep_forever', **changes):
    compressor = IsolatedCompressor(supervisor, spec(function, PluginType.COMPRESSOR))
    return adversarial_gateway(candidates='callback_fixtures:semantic_candidates', evaluator=ExplicitTestEvaluator(), executors=(SemanticCompressionStrategy(compressor),), permissions=ChunkPermissions(compress_indices=frozenset({0})), **changes)

def test_isolated_compressor_estimator_evaluator_use_unchanged_guards(adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=1500)) as supervisor:
        app, pipeline, sent = adversarial_gateway(candidates=IsolatedCandidateSource(supervisor, spec('candidate', PluginType.ESTIMATOR)), evaluator=IsolatedEvaluator(supervisor, spec('evaluator', PluginType.EVALUATOR)), executors=(SemanticCompressionStrategy(IsolatedCompressor(supervisor, spec('compressor', PluginType.COMPRESSOR))),), permissions=ChunkPermissions(compress_indices=frozenset({0})))
        prepared = pipeline.prepare(audit_payload, json.dumps(audit_payload).encode())
        assert prepared.plugin_failure is None and json.loads(prepared.body) != audit_payload
        assert supervisor.stats()['started'] == 3
        assert supervisor.stats()['started'] == 3
        assert not supervisor.stats()['live_worker_pids']

@pytest.mark.parametrize('function', ['sleep_forever', 'cpu_forever', 'crash', 'invalid'])
def test_plugin_failure_raw_fallback_is_original_and_metadata_only(function, adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=500)) as supervisor:
        _, pipeline, _ = pipeline_case(adversarial_gateway, supervisor, function)
        raw = json.dumps(audit_payload).encode()
        prepared = pipeline.prepare(audit_payload, raw)
        assert prepared.body == raw
        assert prepared.plugin_failure.code in {PluginCode.EXECUTION_TIMEOUT, PluginCode.WORKER_FAILED, PluginCode.INVALID_RESULT}
        assert AUDIT_AUTH not in prepared.plugin_failure.to_json()

def test_blocked_privacy_during_saturation_never_forwards(adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0, plugin_execution_timeout_ms=2000)) as supervisor:
        cancel = Event()
        with ThreadPoolExecutor(max_workers=1) as caller:
            hang = caller.submit(supervisor.call, spec('sleep_forever'), {}, cancelled=cancel)
            wait_for(lambda: supervisor.stats()['started'] == 1)
            app, _, sent = pipeline_case(adversarial_gateway, supervisor, security=SecurityPolicy(privacy_status=PrivacyStatus.BLOCKED, allowed_routes=frozenset({('AUDIT', 'MODEL')})))
            try:
                with TestClient(app) as client:
                    response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
                assert response.status_code == 403 and (not sent)
            finally:
                cancel.set()
            assert not hang.result(2).success

@pytest.mark.parametrize('permitted', [True, False])
def test_saturation_uses_current_route_permission(permitted, adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0, plugin_execution_timeout_ms=2000)) as supervisor:
        cancel = Event()
        with ThreadPoolExecutor(max_workers=1) as caller:
            hang = caller.submit(supervisor.call, spec('sleep_forever'), {}, cancelled=cancel)
            wait_for(lambda: supervisor.stats()['started'] == 1)
            policy = SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED, allowed_routes=frozenset({('AUDIT', 'MODEL')}) if permitted else frozenset())
            _, pipeline, sent = pipeline_case(adversarial_gateway, supervisor, security=policy)
            try:
                if permitted:
                    raw = json.dumps(audit_payload).encode()
                    result = pipeline.prepare(audit_payload, raw)
                    assert result.body == raw and result.plugin_failure.code is PluginCode.CAPACITY_EXHAUSTED
                else:
                    with pytest.raises(GatewayError) as error:
                        pipeline.prepare(audit_payload, json.dumps(audit_payload).encode())
                    assert error.value.status_code == 403
                assert not sent
            finally:
                cancel.set()
            hang.result(2)

def test_original_route_revocation_while_isolated_worker_hangs_stops(adversarial_gateway, audit_payload):
    from policy_fixture_control import RevocablePolicy as Guard
    guard = Guard()
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=500)) as supervisor:
        _, pipeline, sent = pipeline_case(adversarial_gateway, supervisor, security=guard.policy)
        guard.bind(pipeline)
        with ThreadPoolExecutor(max_workers=1) as caller:
            task = caller.submit(pipeline.prepare, audit_payload, json.dumps(audit_payload).encode())
            wait_for(lambda: supervisor.stats()['started'] == 1)
            guard.allowed = False
            with pytest.raises(GatewayError) as error:
                task.result(2)
        assert error.value.status_code == 403 and (not sent)

def test_stage_budget_kills_plugin_before_its_longer_deadline(adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000)) as supervisor:
        app, pipeline, sent = pipeline_case(adversarial_gateway, supervisor)
        pipeline.budgets = replace(ExecutionBudgets(), optimizer_max_ms=100)
        with TestClient(app) as client:
            start = monotonic()
            response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
            assert monotonic() - start < 1
            wait_for(lambda: supervisor.stats()['inflight'] == 0)
        assert response.status_code == 200 and json.loads(sent[0].content) == audit_payload
        assert not supervisor.stats()['live_worker_pids'] and supervisor.stats()['inflight'] == 0

def test_client_disconnect_kills_active_plugin_without_dispatch(adversarial_gateway, audit_payload):
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000)) as supervisor:
        app, _, sent = pipeline_case(adversarial_gateway, supervisor)
        raw = json.dumps(audit_payload).encode()
        messages = []
        scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1', 'method': 'POST', 'scheme': 'http', 'path': '/v1/chat/completions', 'raw_path': b'/v1/chat/completions', 'query_string': b'', 'root_path': '', 'headers': [(b'authorization', AUDIT_AUTH.encode()), (b'content-type', b'application/json')], 'server': ('test', 80), 'client': ('127.0.0.1', 2000)}

        async def scenario():
            first = True

            async def receive():
                nonlocal first
                if first:
                    first = False
                    return {'type': 'http.request', 'body': raw, 'more_body': False}
                while supervisor.stats()['started'] == 0:
                    await anyio.sleep(0.005)
                return {'type': 'http.disconnect'}

            async def send(message):
                messages.append(message)
            await app(scope, receive, send)
            deadline = monotonic() + 1
            while supervisor.stats()['inflight'] and monotonic() < deadline:
                await anyio.sleep(0.005)
        anyio.run(scenario)
        assert not sent and supervisor.stats()['inflight'] == 0
        assert not supervisor.stats()['live_worker_pids'] and len(supervisor.stats()['idle_worker_pids']) <= 1

def test_asgi_lifespan_shutdown_reaps_active_worker(adversarial_gateway, audit_payload):
    supervisor = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000))
    app, pipeline, _ = pipeline_case(adversarial_gateway, supervisor)
    with ThreadPoolExecutor(max_workers=1) as caller:
        with TestClient(app):
            task = caller.submit(pipeline.prepare, audit_payload, json.dumps(audit_payload).encode())
            wait_for(lambda: supervisor.stats()['started'] == 1)
        with pytest.raises(GatewayError):
            task.result(2)
    assert supervisor.stats()['closed'] and (not supervisor.stats()['live_worker_pids'])
    assert supervisor.stats()['spawned'] == supervisor.stats()['reaped']

def test_generated_worker_command_line_contains_no_input():
    secret = 'TEST_ONLY_COMMAND_秘密_गुप्त'
    with PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=10000)) as supervisor:
        cancel = Event()
        with ThreadPoolExecutor(max_workers=1) as caller:
            task = caller.submit(supervisor.call, spec('sleep_forever'), {'value': secret}, cancelled=cancel)
            wait_for(lambda: supervisor.stats()['started'] == 1)
            pid = supervisor.stats()['live_worker_pids'][0]
            try:
                if os.name == 'nt':
                    command = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', f"(Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}').CommandLine"], capture_output=True, text=True, timeout=8, check=True).stdout
                else:
                    # GNU ps truncates args to the display width unless -ww is
                    # used. Inspect the full argv so both marker and secret
                    # assertions cover the complete worker command line.
                    command = subprocess.run(['ps', '-ww', '-p', str(pid), '-o', 'args='], capture_output=True, text=True, timeout=3, check=True).stdout
                assert command.strip() and secret not in command and ('sleep_forever' not in command)
                assert 'spawn_main' in command
            finally:
                cancel.set()
            task.result(2)
