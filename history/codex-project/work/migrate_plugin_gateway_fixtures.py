import ast
from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
file=root/'tests/adversarial/test_plugin_gateway.py'
source=file.read_text(encoding='utf-8')
backup=Path(__file__).resolve().parent/'regression-originals'/file.relative_to(root)
backup.parent.mkdir(parents=True,exist_ok=True)
if not backup.exists(): backup.write_text(source,encoding='utf-8')
tree=ast.parse(source)
tree.body.insert(0,ast.ImportFrom('policy_fixture_control',[ast.alias('RevocablePolicy',None)],0))
class Migrate(ast.NodeTransformer):
    def visit_Call(self,node):
        node=self.generic_visit(node)
        for keyword in node.keywords:
            if keyword.arg=='candidates' and isinstance(keyword.value,ast.Lambda):
                keyword.value=ast.Constant('callback_fixtures:semantic_candidates')
            if keyword.arg=='security' and isinstance(keyword.value,ast.Name) and keyword.value.id=='guard':
                keyword.value=ast.Attribute(ast.Name('guard',ast.Load()),'policy',ast.Load())
        return node
    def visit_ClassDef(self,node):
        if node.name=='Guard':
            return ast.ImportFrom('policy_fixture_control',[ast.alias('RevocablePolicy','Guard')],0)
        return node
    def visit_Assign(self,node):
        node=self.generic_visit(node)
        if isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id=='pipeline_case':
            names=[n.id for n in ast.walk(node.targets[0]) if isinstance(n,ast.Name)]
            if 'pipeline' in names:
                if any(k.arg=='security' and isinstance(k.value,ast.Attribute) and isinstance(k.value.value,ast.Name) and k.value.value.id=='guard' for k in node.value.keywords):
                    return [node,ast.Expr(ast.Call(ast.Attribute(ast.Name('guard',ast.Load()),'bind',ast.Load()),[ast.Name('pipeline',ast.Load())],[]))]
        return node
tree=Migrate().visit(tree); ast.fix_missing_locations(tree)
file.write_text(ast.unparse(tree)+'\n',encoding='utf-8')
