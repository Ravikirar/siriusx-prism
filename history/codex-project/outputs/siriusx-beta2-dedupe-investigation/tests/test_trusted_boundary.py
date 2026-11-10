"""Adversarial evidence for the CLOSED offline interface, not a release feature."""
import ast
import asyncio
from dataclasses import asdict, replace
import json
from pathlib import Path
from threading import Event
from time import perf_counter

import pytest
import kernel
from probe_common import Job, fixture, COHORTS, LAYOUTS, contract, linear_context, MAX_NATIVE_BYTES
from kernel import TrustedRunner, Stopped, _execute
from siriusx_beta2 import fixtures as f
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.cache_applicability import GEMINI_RULES, CacheRequestMetadata, classify_cache, CacheState
from siriusx_beta2.economics import quote_uncached
from siriusx_optimizer.plugins.execution import is_internal_strategy
from siriusx_optimizer.plugins.registration import register_callback, ExecutionClass
from siriusx_optimizer.strategies import DeduplicateStrategy
from siriusx_optimizer.enums import QualityStatus


@pytest.mark.parametrize('cohort', list(COHORTS))
@pytest.mark.parametrize('layout', LAYOUTS)
def test_finite_fixtures_preserve_unique_evidence_tools_prefix_and_linear_permissions(cohort, layout):
    original, removable = fixture(Job(cohort, layout))
    config, pricing, caps = contract()
    ctx = linear_context(original, removable, pricing, caps, config.execution_usd_per_second)
    # Run all checks independently of elapsed-time qualification (which is
    # measured separately); never turn a timing failure into quality PASS.
    optimized = f.distinct(original)
    evaluation = f.integrity(original, optimized, ctx)
    assert evaluation.status is QualityStatus.PASS
    assert optimized['messages'] == original['messages']
    assert optimized['tools'] == original['tools']
    assert optimized['response_format'] == original['response_format']
    expected = frozenset(i for i, doc in enumerate(original['retrieved_documents'])
                         if doc in original['retrieved_documents'][:i])
    assert removable == expected == ctx.chunk_permissions.deduplicate_indices
    assert len(f.p.encode(f.native(f.render(original)))) <= MAX_NATIVE_BYTES
    assert config.maximum_request_tokens == 65000 and ctx.policy.max_added_latency_ms == 500


@pytest.mark.parametrize('cohort', ['MEDIUM','LARGE','VERY_LARGE'])
def test_linear_context_has_identical_original_planning_metadata(cohort):
    original, removable = fixture(Job(cohort))
    c,p,caps = contract()
    old = f.context(original,p,caps,float(c.execution_usd_per_second))
    new = linear_context(original,removable,p,caps,c.execution_usd_per_second)
    # Each active analyzer call generates an opaque ID; all derived/planning
    # metadata must match independently of that deliberate random identity.
    assert old.features == replace(new.features, request_id=old.features.request_id)
    assert old.decision == new.decision
    assert old.chunk_permissions == new.chunk_permissions
    assert replace(old.policy,max_added_latency_ms=500) == new.policy


@pytest.mark.parametrize('field', ['cohort','layout','nonce'])
@pytest.mark.parametrize('value', [None, {}, [], 0, True, 'SECRET_秘密', 'x'*10000])
def test_malformed_closed_jobs_rejected_without_sensitive_error(field,value):
    data = asdict(Job('MEDIUM'))
    data[field] = value
    with pytest.raises(ValueError, match='^OFFLINE_JOB_INVALID$') as caught:
        Job(**data)
    assert 'SECRET' not in str(caught.value) and '秘密' not in str(caught.value)


def test_hostile_objects_and_subclasses_never_run_hooks():
    class Hostile:
        def __getattribute__(self, name):
            raise AssertionError('USER_HOOK_RAN')
    class CustomJob(Job):
        pass
    for value in (Hostile(), CustomJob('MEDIUM'), lambda: None):
        with pytest.raises(ValueError,match='OFFLINE_JOB_INVALID'):
            asyncio.run(TrustedRunner().run(value))


def test_invalid_mutated_job_cannot_bypass_bound():
    job = Job('MEDIUM')
    object.__setattr__(job,'nonce','x'*1000000)
    with pytest.raises(ValueError,match='OFFLINE_JOB_INVALID'):
        fixture(job)


@pytest.mark.parametrize('mutation', ['number','negation','modal','entity','variable','code','schema','tool','prefix','source'])
def test_independent_integrity_rejects_every_protected_mutation(mutation):
    original, removable = fixture(Job('MEDIUM'))
    original['messages'][0]['content'] += '\nProtected {{customer_id}}.\n```python\nvalue = 50\n```'
    c,p,caps = contract()
    ctx = linear_context(original,removable,p,caps,c.execution_usd_per_second)
    changed = f.distinct(original)
    if mutation in ('number','negation','modal','entity','source'):
        doc = changed['retrieved_documents'][0]
        if mutation == 'source': doc['source'] = 'WRONG_SOURCE'
        else:
            before,after = {'number':('50','500'), 'negation':('not 500','include 500'),
                'modal':('permitted','optional'), 'entity':('Atlas','Unknown')}[mutation]
            doc['content'] = doc['content'].replace(before,after,1)
    elif mutation == 'variable':
        changed['messages'][0]['content'] = changed['messages'][0]['content'].replace('{{customer_id}}','')
    elif mutation == 'code':
        changed['messages'][0]['content'] = changed['messages'][0]['content'].replace('value = 50','value = 500')
    elif mutation == 'schema':
        changed['response_format']['json_schema']['schema']['required'] = []
    elif mutation == 'tool':
        changed['messages'][3]['tool_call_id'] = 'missing_call'
    elif mutation == 'prefix':
        changed['messages'][0]['content'] += 'Changed invariant'
    with pytest.raises((ValueError,f.p.Stop)):
        f.integrity(original,changed,ctx)


def test_static_owned_dispatch_has_no_executable_user_parameters_or_network():
    assert is_internal_strategy(DeduplicateStrategy())
    tree = ast.parse(Path(kernel.__file__).read_text())
    forbidden = {'eval','exec','__import__','getattr','import_module','connect','urlopen','requests','httpx','socket'}
    for node in ast.walk(tree):
        if isinstance(node,ast.Name):
            assert node.id not in forbidden
        elif isinstance(node,ast.Attribute):
            assert node.attr not in forbidden
    assert set(Job.__dataclass_fields__) == {'cohort','layout','nonce'}
    assert 'callback' not in TrustedRunner.run.__code__.co_varnames


def custom_callback(value):
    return value


def test_custom_callbacks_do_not_gain_internal_classification():
    registration = register_callback(custom_callback)
    assert registration.execution_class is ExecutionClass.SYNC_EXTERNAL
    # Non-importable references are rejected; compatible references still
    # require a process. Neither registration can opt into parent execution.
    assert registration.isolation_compatible == (registration.reference is not None)


@pytest.mark.parametrize('cached', [None,0,10])
def test_actual_gemini_still_has_no_missing_accounting_bypass(cached):
    state = classify_cache(CacheRequestMetadata('GEMINI',BetaConfig().model,'GEMINI_DEVELOPER_GENERATE_CONTENT',
        input_tokens=64000,exact_input_count=True,explicit_cache_attached=False,cached_input_tokens=cached),GEMINI_RULES)
    assert not state.missing_accounting_bypass_allowed
    if not cached:
        assert state.cache_state is CacheState.UNKNOWN
    q = quote_uncached(BetaConfig(),64000,38400,100,state)
    assert not q.accepted


def test_cancellation_drains_owned_work_before_readmission(monkeypatch):
    entered, left = Event(), Event()
    def controlled(job,stopped):
        entered.set()
        while not stopped.wait(.002):
            pass
        left.set()
        raise Stopped()
    monkeypatch.setattr(kernel,'_execute',controlled)
    async def check():
        runner = TrustedRunner()
        task = asyncio.create_task(runner.run(Job('MEDIUM')))
        while not entered.is_set(): await asyncio.sleep(.001)
        with pytest.raises(Stopped): await runner.run(Job('MEDIUM'))
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert left.is_set() and runner.active == 0
        runner.close()
    asyncio.run(check())


def test_deadline_does_not_release_straggler_or_return_optimized(monkeypatch):
    stopped_at = []
    def controlled(job,stopped):
        stopped.wait()
        stopped_at.append(perf_counter())
        raise Stopped({'timings': {'integrity_evaluation': 501}})
    monkeypatch.setattr(kernel,'_execute',controlled)
    async def check():
        runner = TrustedRunner()
        with pytest.raises(TimeoutError): await runner.run(Job('MEDIUM'))
        assert stopped_at and runner.active == 0
        assert runner.last_observation['timings']['integrity_evaluation'] == 501
        runner.close()
    asyncio.run(check())


def test_pre_cancelled_work_never_constructs_content(monkeypatch):
    stopped = Event(); stopped.set()
    def forbidden(*args): pytest.fail('CANCELLED_WORK_CONSTRUCTED_CONTENT')
    monkeypatch.setattr(kernel,'fixture',forbidden)
    with pytest.raises(Stopped): _execute(Job('MEDIUM'),stopped)


def test_measurements_have_no_sensitive_payload_fields():
    root = Path(__file__).resolve().parents[1]
    forbidden = {'prompt','messages','content','authorization','api_key','secret','embedding','transformed_request'}
    def walk(value):
        if type(value) is dict:
            assert not (set(value) & forbidden)
            for item in value.values(): walk(item)
        elif type(value) is list:
            for item in value: walk(item)
    for filename in ('diagnostic-samples.json','run1-samples.json','run2-samples.json','run3-samples.json'):
        if (root/filename).exists():
            data = (root/filename).read_text()
            assert f.SYSTEM not in data and 'TEST_DATA_AUTH' not in data
            walk(json.loads(data))
