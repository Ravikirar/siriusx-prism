from dataclasses import replace
import json
from threading import Event
from time import monotonic
import anyio
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer.gateway.budgets import ExecutionBudgets, offload_prepare, _POOL
from siriusx_optimizer.strategies import SemanticCompressionStrategy, ChunkPermissions
from .conftest import AUDIT_AUTH

@pytest.mark.parametrize('stage', ['planner', 'optimizer', 'evaluator', 'analyzer', 'total'])
@pytest.mark.parametrize('permitted', [True, False])
def test_deadline_rechecks_current_privacy_and_cannot_dispatch_late(stage, permitted, adversarial_gateway, audit_payload, monkeypatch, caplog):
    from callback_fixtures import StagedCandidates, StagedCompressor, StagedEvaluator, delayed_analyzer
    from policy_fixture_control import RevocablePolicy, WorkerObservation
    release, exited = (Event(), Event())
    guard = RevocablePolicy()
    app, pipeline, sent = adversarial_gateway(security=guard.policy, candidates=StagedCandidates(stage in {'planner', 'total'}), executors=(SemanticCompressionStrategy(StagedCompressor(stage == 'optimizer')),), evaluator=StagedEvaluator(stage == 'evaluator'), permissions=ChunkPermissions(compress_indices=frozenset({0})))
    guard.bind(pipeline)
    if stage == 'analyzer':
        import siriusx_optimizer.gateway.pipeline as module
        monkeypatch.setattr(module, 'analyze_request', delayed_analyzer)
    observer = WorkerObservation(pipeline.callback_supervisor, target={'planner': 1, 'total': 1, 'analyzer': 1, 'optimizer': 2, 'evaluator': 3}[stage], exited=exited, action=lambda: setattr(guard, 'allowed', permitted))
    field = 'total_optimization_max_ms' if stage == 'total' else stage + '_max_ms'
    pipeline.budgets = replace(ExecutionBudgets(), **{field: 40})
    try:
        with TestClient(app) as client:
            start = monotonic()
            response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
            assert monotonic() - start < 0.6
        expected = 403 if not permitted else 422 if stage == 'analyzer' else 200
        assert response.status_code == expected
        assert len(sent) == int(expected == 200)
        if sent:
            assert json.loads(sent[0].content) == audit_payload
        assert AUDIT_AUTH not in response.text + caplog.text
        size = len(sent)
    finally:
        release.set()
        assert exited.wait(1)
    anyio.run(lambda: anyio.sleep(0.02))
    assert len(sent) == size
    observer.close()

def test_cpu_plugin_offload_keeps_event_loop_responsive(adversarial_gateway, audit_payload):
    from policy_fixture_control import WorkerObservation
    entered, release = (Event(), Event())
    _, pipeline, _ = adversarial_gateway(candidates='callback_fixtures:hanging_candidates')
    observer = WorkerObservation(pipeline.callback_supervisor, entered=entered, release=release, started=True)

    async def scenario():
        ticks = 0

        async def work():
            await offload_prepare(pipeline, json.dumps(audit_payload).encode())
        try:
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(work)
                while not entered.is_set():
                    await anyio.sleep(0.001)
                for _ in range(15):
                    await anyio.sleep(0.002)
                    ticks += 1
                release.set()
        finally:
            release.set()
        assert ticks == 15
    anyio.run(scenario)
    observer.close()

def test_concurrency_is_bounded_and_detached(adversarial_gateway, audit_payload):
    from policy_fixture_control import WorkerObservation
    maximum = completed = 0
    _, pipeline, _ = adversarial_gateway(candidates='callback_fixtures:briefly_delayed_candidates')
    # This test isolates capacity behavior. Cold OS worker creation is part of
    # service startup, and stage-deadline behavior is covered above.
    pipeline.callback_supervisor.startup(warm_workers=4)
    pipeline.budgets = replace(ExecutionBudgets(), analyzer_max_ms=15000, planner_max_ms=15000,
        total_optimization_max_ms=20000)
    observer = WorkerObservation(pipeline.callback_supervisor)
    body = json.dumps(audit_payload).encode()

    async def scenario():
        async with anyio.create_task_group() as tasks:
            for _ in range(25):
                tasks.start_soon(offload_prepare, pipeline, body)
    anyio.run(scenario)
    completed = pipeline.callback_supervisor.stats()['started']
    maximum = observer.peak
    observer.close()
    assert completed == 25 and 1 <= maximum <= 4 and (_POOL._max_workers == 4)
    assert json.dumps(audit_payload).encode() == body

@pytest.mark.parametrize('bad', [0, -1, float('nan'), float('inf'), 1e+100, True])
def test_budget_configuration_is_finite_positive_bounded(bad):
    with pytest.raises(ValueError):
        ExecutionBudgets(optimizer_max_ms=bad)
