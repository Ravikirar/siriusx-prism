import ast
from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
backup=Path(__file__).resolve().parent/'regression-originals'
def statements(source): return ast.parse(source).body
def before_assignment(body,name):
    return next(i for i,n in enumerate(body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
def save(file,tree,original):
    destination=backup/file.relative_to(root); destination.parent.mkdir(parents=True,exist_ok=True)
    if not destination.exists(): destination.write_text(original,encoding='utf-8')
    ast.fix_missing_locations(tree); file.write_text(ast.unparse(tree)+'\n',encoding='utf-8')
file=root/'tests/adversarial/test_remediation_budgets.py'; original=file.read_text(encoding='utf-8'); tree=ast.parse(original)
for node in tree.body:
    if not isinstance(node,ast.FunctionDef): continue
    if node.name=='test_deadline_rechecks_current_privacy_and_cannot_dispatch_late':
        at=before_assignment(node.body,'field')
        node.body=statements('''
from callback_fixtures import StagedCandidates, StagedCompressor, StagedEvaluator, delayed_analyzer
from policy_fixture_control import RevocablePolicy, WorkerObservation
release, exited = Event(), Event()
guard = RevocablePolicy()
app, pipeline, sent = adversarial_gateway(security=guard.policy, candidates=StagedCandidates(stage in {'planner','total'}),
    executors=(SemanticCompressionStrategy(StagedCompressor(stage=='optimizer')),), evaluator=StagedEvaluator(stage=='evaluator'),
    permissions=ChunkPermissions(compress_indices=frozenset({0})))
guard.bind(pipeline)
if stage=='analyzer':
    import siriusx_optimizer.gateway.pipeline as module
    monkeypatch.setattr(module,'analyze_request',delayed_analyzer)
observer=WorkerObservation(pipeline.callback_supervisor, target={'planner':1,'total':1,'analyzer':1,'optimizer':2,'evaluator':3}[stage],
    exited=exited,action=lambda:setattr(guard,'allowed',permitted))
''')+node.body[at:]+statements('observer.close()')
    if node.name=='test_cpu_plugin_offload_keeps_event_loop_responsive':
        at=next(i for i,n in enumerate(node.body) if isinstance(n,ast.AsyncFunctionDef))
        node.body=statements('''
from policy_fixture_control import WorkerObservation
entered, release = Event(), Event()
_, pipeline, _ = adversarial_gateway(candidates='callback_fixtures:hanging_candidates')
observer=WorkerObservation(pipeline.callback_supervisor, entered=entered, release=release, started=True)
''')+node.body[at:]+statements('observer.close()')
    if node.name=='test_concurrency_is_bounded_and_detached':
        at=before_assignment(node.body,'body')
        node.body=statements('''
from policy_fixture_control import WorkerObservation
lock=Lock(); active=maximum=completed=0
_, pipeline, _ = adversarial_gateway(candidates='callback_fixtures:briefly_delayed_candidates')
observer=WorkerObservation(pipeline.callback_supervisor)
''')+node.body[at:]
        at=next(i for i,n in enumerate(node.body) if isinstance(n,ast.Assert))
        node.body[at:at]=statements("completed=pipeline.callback_supervisor.stats()['callbacks_started']; maximum=observer.peak; observer.close()")
save(file,tree,original)
file=root/'tests/adversarial/test_privacy_routing.py'; original=file.read_text(encoding='utf-8'); tree=ast.parse(original)
for node in tree.body:
    if not isinstance(node,ast.FunctionDef): continue
    if node.name=='test_faults_cannot_forward_optimized_or_bypass_current_permission':
        at=before_assignment(node.body,'raw')
        node.body=statements('''
from policy_fixture_control import FaultPolicy, WorkerObservation
from callback_fixtures import FaultExecutor, FaultEvaluator
guard=FaultPolicy(revocation)
app, pipeline, sent=adversarial_gateway(security=guard.policy,
    candidates='callback_fixtures:crashing_candidates' if fault=='optimizer_crash' else 'callback_fixtures:dedup_candidates',
    evaluator=FaultEvaluator(fault), executors=(FaultExecutor(),) if fault=='executor_crash' else None)
guard.bind(pipeline)
observer=WorkerObservation(pipeline.callback_supervisor,target=1 if fault=='optimizer_crash' else 2,
    started=True,action=lambda:setattr(guard,'revoked',True))
''')+node.body[at:]+statements('observer.close()')
    if node.name=='test_forbidden_destination_is_stop_even_if_original_route_allowed':
        for i,n in enumerate(node.body):
            if isinstance(n,ast.FunctionDef) and n.name=='route':
                node.body[i]=ast.ImportFrom('callback_fixtures',[ast.alias('audit_route','route')],0)
save(file,tree,original)
file=root/'tests/test_security.py'; original=file.read_text(encoding='utf-8'); tree=ast.parse(original)
for node in tree.body:
    if not isinstance(node,ast.FunctionDef): continue
    if node.name=='test_privacy_revocation_prevents_raw_fallback_after_crash':
        at=before_assignment(node.body,'request')
        node.body=statements('''
from policy_fixture_control import FaultPolicy, WorkerObservation
from callback_fixtures import FaultEvaluator
guard=FaultPolicy('privacy','TEST','MODEL')
app,pipeline,observed=gateway_factory(security=guard.policy,
    candidates='callback_fixtures:crashing_candidates' if stage=='optimizer' else dedup_candidates,
    evaluator=FaultEvaluator('evaluator_crash'))
guard.bind(pipeline)
observer=WorkerObservation(pipeline.callback_supervisor,target=1 if stage=='optimizer' else 2,
    started=True,action=lambda:setattr(guard,'revoked',True))
''')+node.body[at:]+statements('observer.close()')
    if node.name=='test_explicit_privacy_exception_never_triggers_generic_raw_fallback':
        for i,n in enumerate(node.body):
            if isinstance(n,ast.ClassDef) and n.name in {'Executor','Evaluator'}:
                node.body[i]=ast.ImportFrom('callback_fixtures',[ast.alias('PrivacyException'+n.name,n.name)],0)
    if node.name=='test_cross_provider_auth_forwarding_is_separately_opt_in':
        for i,n in enumerate(node.body):
            if isinstance(n,ast.FunctionDef) and n.name=='source':
                node.body[i]=ast.ImportFrom('callback_fixtures',[ast.alias('other_provider_route','source')],0)
save(file,tree,original)
