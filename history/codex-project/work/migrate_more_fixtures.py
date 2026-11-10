"""Lift fixture callbacks while preserving test and callback failure oracles."""
import ast, copy, symtable
from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
backup=Path(__file__).resolve().parent/'regression-originals'
bundlefile=root/'tests/legacy_fixtures.py'
bundle=ast.parse(bundlefile.read_text(encoding='utf-8'))
bundle.body+=ast.parse('from siriusx_optimizer.post_execution import ExecutionObservation\nfrom siriusx_optimizer.strategies.semantic_compression import CompressorOutput\nfrom siriusx_optimizer.gateway.security import GatewayError, GatewayCode, SecurityDecision\nfrom legacy_fixtures import Fixture_test_known_blockers_ExplicitTestEvaluator_36 as ExplicitTestEvaluator\nAUDIT_SECRET="AUDIT_CUSTOMER_秘密_गुप्त_🔐"\n').body
# Existing bundle class name may differ after original async fixture formatting.
explicit=next(node.name for node in bundle.body if isinstance(node,ast.ClassDef) and 'ExplicitTestEvaluator' in node.name)
for node in bundle.body:
    if isinstance(node,ast.ImportFrom) and node.module=='legacy_fixtures':
        node.names[0].name=explicit
paths=['tests/adversarial/test_prefix_and_shapes.py','tests/adversarial/test_remediation_economics.py','tests/test_fallback.py','tests/test_analyzer.py','tests/test_security.py']
class RewriteFree(ast.NodeTransformer):
    def __init__(self,names): self.names=names
    def visit_Name(self,node):
        if node.id in self.names and isinstance(node.ctx,ast.Load):
            return ast.Attribute(ast.Name('self',ast.Load()),'_fixture_'+node.id,ast.Load())
        return node
for relative in paths:
    file=root/relative; source=file.read_text(encoding='utf-8')
    original=backup/relative; original.parent.mkdir(parents=True,exist_ok=True)
    if not original.exists(): original.write_text(source,encoding='utf-8')
    tree=ast.parse(source); tables={}
    def walk(table):
        tables[table.get_lineno()]=table
        for child in table.get_children(): walk(child)
    walk(symtable.symtable(source,str(file),'exec'))
    captures={}; mappings={}
    class Migrate(ast.NodeTransformer):
        def visit_ClassDef(self,node):
            table=tables.get(node.lineno)
            frees=set()
            if table:
                for child in table.get_children():
                    frees.update(s.get_name() for s in child.get_symbols() if s.is_free() and s.get_name()!='__class__')
            if frees & {'guard','stop','block'}: return node
            lifted=copy.deepcopy(node); name='Fixture_'+file.stem+'_'+node.name+'_'+str(node.lineno); lifted.name=name
            for member in lifted.body:
                if isinstance(member,ast.FunctionDef): RewriteFree(frees).visit(member)
            if frees:
                init=next((m for m in lifted.body if isinstance(m,ast.FunctionDef) and m.name=='__init__'),None)
                if init is None:
                    init=ast.FunctionDef('__init__',ast.arguments(posonlyargs=[],args=[ast.arg('self')],kwonlyargs=[],kw_defaults=[],defaults=[]),[],[],None); lifted.body.insert(0,init)
                for free in sorted(frees):
                    init.args.kwonlyargs.append(ast.arg('_fixture_'+free)); init.args.kw_defaults.append(None)
                    init.body.insert(0,ast.Assign([ast.Attribute(ast.Name('self',ast.Load()),'_fixture_'+free,ast.Store())],ast.Name('_fixture_'+free,ast.Load())))
            bundle.body.append(lifted); captures[node.name]=frees
            return ast.ImportFrom('legacy_fixtures',[ast.alias(name,node.name)],0)
        def visit_FunctionDef(self,node):
            if node.name.startswith('test_') or node.decorator_list: return self.generic_visit(node)
            if node.name not in {'dedup','source','candidates','route','local_count','stop'}: return self.generic_visit(node)
            table=tables.get(node.lineno)
            if table and any(s.is_free() for s in table.get_symbols()): return self.generic_visit(node)
            # Route/stop helper functions may import their own dependencies.
            name='Fixture_'+file.stem+'_'+node.name+'_'+str(node.lineno)
            lifted=copy.deepcopy(node); lifted.name=name
            bundle.body.append(lifted); mappings[node.name]=name
            return ast.ImportFrom('legacy_fixtures',[ast.alias(name,node.name)],0)
        def visit_Call(self,node):
            node=self.generic_visit(node)
            if isinstance(node.func,ast.Name) and node.func.id in captures:
                node.keywords += [ast.keyword('_fixture_'+free,ast.Name(free,ast.Load())) for free in sorted(captures[node.func.id])]
            for keyword in node.keywords:
                if keyword.arg=='candidates' and isinstance(keyword.value,ast.Lambda):
                    # These three lambdas are identical semantic candidate fixtures.
                    assert 'SEMANTIC_COMPRESSION' in ast.unparse(keyword.value)
                    keyword.value=ast.Constant('callback_fixtures:semantic_candidates')
            return node
    tree=Migrate().visit(tree); ast.fix_missing_locations(tree); file.write_text(ast.unparse(tree)+'\n',encoding='utf-8')
ast.fix_missing_locations(bundle); bundlefile.write_text(ast.unparse(bundle)+'\n',encoding='utf-8')
