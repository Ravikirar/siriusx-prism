"""Lift local class fixtures; assertions and parametrization stay intact."""
import ast, copy, symtable
from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
backup=Path(__file__).resolve().parent/'regression-originals'
paths=[root/'tests/test_gateway.py',root/'tests/adversarial/test_known_blockers.py']
paths+=list((root/'tests/strategies').glob('*.py'))
bundle=ast.parse('from copy import deepcopy\nfrom dataclasses import replace\nfrom decimal import Decimal\nimport json\nimport time\nfrom siriusx_optimizer import *\nfrom siriusx_optimizer.evaluation import SemanticCheck, SemanticSummary\nfrom siriusx_optimizer.tokenization import TokenCount\nfrom siriusx_optimizer.strategies import *\nfrom siriusx_optimizer.strategies.base import *\nfrom siriusx_optimizer.gateway.security import SecurityPolicy\nfrom siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy\n')
bundle.body+=ast.parse('''def profitable_candidate(features, pricing, caps, policy, strategy=Strategy.DEDUPLICATE):
    return estimate_strategy(features, pricing, caps, policy, StrategyProjection(strategy=strategy,
        input_tokens=max(1, features.original_input_tokens // 4), output_tokens=features.estimated_output_tokens,
        quality_failure_probability=0, quality_confidence=1))
''').body
table_by_line={}
def record(table):
    table_by_line[table.get_lineno()]=table
    for child in table.get_children(): record(child)
class FreeRewrite(ast.NodeTransformer):
    def __init__(self,names): self.names=names
    def visit_Name(self,n):
        if n.id in self.names and isinstance(n.ctx,ast.Load):
            return ast.Attribute(ast.Name('self',ast.Load()),'_fixture_'+n.id,ast.Load())
        return n
for file in paths:
    text=file.read_text(encoding='utf-8')
    original=backup/file.relative_to(root)
    original.parent.mkdir(parents=True,exist_ok=True)
    if not original.exists(): original.write_text(text,encoding='utf-8')
    tree=ast.parse(text)
    table_by_line.clear(); record(symtable.symtable(text,str(file),'exec'))
    captures={}
    for node in list(tree.body):
        if isinstance(node,ast.FunctionDef) and node.name in {'dedup_candidates','route_candidates'}:
            bundle.body.append(copy.deepcopy(node))
            index=tree.body.index(node)
            tree.body[index]=ast.ImportFrom('legacy_fixtures',[ast.alias(node.name,node.name)],0)
    class Hoist(ast.NodeTransformer):
        def visit_ClassDef(self,node):
            table=table_by_line.get(node.lineno)
            if table is None: return node
            frees=set()
            for child in table.get_children():
                frees.update(symbol.get_name() for symbol in child.get_symbols() if symbol.is_free() and symbol.get_name()!='__class__')
            if frees & {'block','guard','calls','release','exited','entered'}: return node
            name='Fixture_'+file.stem+'_'+node.name+'_'+str(node.lineno)
            lifted=copy.deepcopy(node); lifted.name=name
            if frees:
                for member in lifted.body:
                    if isinstance(member,ast.FunctionDef): FreeRewrite(frees).visit(member)
                constructor=next((m for m in lifted.body if isinstance(m,ast.FunctionDef) and m.name=='__init__'),None)
                if constructor is None:
                    constructor=ast.FunctionDef('__init__',ast.arguments(posonlyargs=[],args=[ast.arg('self')],kwonlyargs=[],kw_defaults=[],defaults=[]),[],[],None)
                    lifted.body.insert(0,constructor)
                for free in sorted(frees):
                    constructor.args.kwonlyargs.append(ast.arg('_fixture_'+free)); constructor.args.kw_defaults.append(None)
                    constructor.body.insert(0,ast.Assign([ast.Attribute(ast.Name('self',ast.Load()),'_fixture_'+free,ast.Store())],ast.Name('_fixture_'+free,ast.Load())))
            bundle.body.append(lifted); captures[node.name]=frees
            return ast.ImportFrom('legacy_fixtures',[ast.alias(name,node.name)],0)
        def visit_Call(self,node):
            node=self.generic_visit(node)
            if isinstance(node.func,ast.Name) and node.func.id in captures:
                for free in sorted(captures[node.func.id]):
                    node.keywords.append(ast.keyword('_fixture_'+free,ast.Name(free,ast.Load())))
            return node
    tree=Hoist().visit(tree); ast.fix_missing_locations(tree)
    file.write_text(ast.unparse(tree)+'\n',encoding='utf-8')
ast.fix_missing_locations(bundle)
(root/'tests/legacy_fixtures.py').write_text('"""Importable isolated fixtures; synthetic TEST DATA only."""\n'+ast.unparse(bundle)+'\n',encoding='utf-8')
