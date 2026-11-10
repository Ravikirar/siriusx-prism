"""Ten clock pairs per evaluation, no recursion/per-token profiling.

An in-memory AST copy wraps the fixed deterministic check statements. Frozen
files, registered strategy methods and production evaluators are not changed.
No argument, intermediate text or result representation is recorded.
"""
import ast
from contextlib import contextmanager
import inspect
import json
from pathlib import Path
from time import perf_counter
from statistics import median

import siriusx_optimizer.evaluation as evaluation
from siriusx_beta2 import fixtures as f
from probe_common import Job, fixture, contract, linear_context, stats

HERE = Path(__file__).resolve().parent


def run(samples=30):
    values = {}
    @contextmanager
    def measure(name):
        start = perf_counter()
        try:
            yield
        finally:
            values[name] = values.get(name,0)+(perf_counter()-start)*1000
    tree = ast.parse(inspect.getsource(evaluation._evaluate))
    class Boundaries(ast.NodeTransformer):
        def visit_If(self,node):
            source = ast.unparse(node.test)
            self.generic_visit(node)
            label = ('CODE_FULL_STAGE' if source == 'promises_code_integrity' else
                'STRUCTURE_FULL_STAGE' if 'require_json_structure' in source else None)
            if label:
                return ast.With(items=[ast.withitem(ast.Call(ast.Name('_measure_check',ast.Load()),
                    [ast.Constant(label)],[]),None)],body=[node])
            return node
        def visit_Expr(self,node):
            if (isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name)
                    and node.value.func.id == 'check' and node.value.args
                    and isinstance(node.value.args[0],ast.Attribute)):
                tag = node.value.args[0].attr
                if tag in {'CODE','STRUCTURE'}:
                    tag += '_CONDITION_ONLY'
                return ast.With(items=[ast.withitem(ast.Call(ast.Name('_measure_check',ast.Load()),
                    [ast.Constant(tag)],[]),None)],body=[node])
            return self.generic_visit(node)
    tree = Boundaries().visit(tree)
    ast.fix_missing_locations(tree)
    namespace = dict(evaluation.__dict__)
    namespace['_measure_check'] = measure
    exec(compile(tree,'<offline_coarse_check_boundaries>','exec'),namespace)
    original = evaluation._evaluate
    rows = []
    try:
        evaluation._evaluate = namespace['_evaluate']
        for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
            request,removable = fixture(Job(cohort))
            config,pricing,caps = contract()
            ctx = linear_context(request,removable,pricing,caps,config.execution_usd_per_second)
            optimized = f.distinct(request)
            for _ in range(samples):
                values.clear()
                started = perf_counter()
                result = f.integrity(request,optimized,ctx)
                assert result.status.value == 'PASS'
                rows.append({'cohort':cohort,'integrity_ms':(perf_counter()-started)*1000,
                             'checks_ms':dict(values)})
    finally:
        evaluation._evaluate = original
    summary = {}
    for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
        part = [row for row in rows if row['cohort'] == cohort]
        keys = sorted(set().union(*(row['checks_ms'] for row in part)))
        def quantiles(items):
            return {**stats(items),'median':median(items)}
        summary[cohort] = {'samples':len(part),'integrity_ms':quantiles([row['integrity_ms'] for row in part]),
            'checks_ms':{key:quantiles([row['checks_ms'].get(key,0) for row in part]) for key in keys}}
    summary['method'] = {'network_calls':0,'clock_pairs_per_evaluation':10,
        'input_or_output_recorded':False,'rc1_files_changed':False,
        'qualification':False,'purpose':'DIAGNOSE_FIXED_CHECK_COST_NOT_REPLACE_EVALUATION'}
    (HERE/'quality-check-breakdown.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({cohort:summary[cohort]['checks_ms'] for cohort in ('MEDIUM','LARGE','VERY_LARGE')}),flush=True)


if __name__ == '__main__':
    run()
