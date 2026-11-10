"""Migrate provider mock setup; verify every assertion AST is unchanged."""
import ast
from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
backup=Path(__file__).resolve().parent/'regression-originals'
class AsyncMocks(ast.NodeTransformer):
    serial=0
    def lexical_nodes(self, node):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            return
        yield node
        for child in ast.iter_child_nodes(node):
            yield from self.lexical_nodes(child)
    def visit_FunctionDef(self,node):
        node=self.generic_visit(node)
        if node.name in {'handler','upstream'}:
            node=ast.AsyncFunctionDef(name=node.name,args=node.args,body=node.body,decorator_list=node.decorator_list,returns=node.returns,type_comment=node.type_comment)
        return node
    def visit_Call(self,node):
        node=self.generic_visit(node)
        if isinstance(node.func,ast.Name) and node.func.id=='handler':
            return ast.Await(value=node)
        return node
    def visit(self,node):
        # Lambda expressions are replaced in their lexical block by native async
        # definitions whose bodies are the exact original expressions.
        for field,value in ast.iter_fields(node):
            if isinstance(value,list) and value and all(isinstance(item,ast.stmt) for item in value):
                statements=[]
                for statement in value:
                    additions=[]
                    for item in self.lexical_nodes(statement):
                        if isinstance(item,ast.Call):
                            slots=[]
                            if isinstance(item.func,ast.Attribute) and item.func.attr=='MockTransport' and item.args:
                                slots.append((item.args,0))
                            for keyword in item.keywords:
                                if keyword.arg=='handler': slots.append((keyword,'value'))
                            for container,key in slots:
                                expression=container[key] if isinstance(container,list) else getattr(container,key)
                                if isinstance(expression,ast.Lambda):
                                    self.serial+=1
                                    name=f'async_provider_fixture_{self.serial}'
                                    additions.append(ast.AsyncFunctionDef(name=name,args=expression.args,body=[ast.Return(expression.body)],decorator_list=[]))
                                    if isinstance(container,list): container[key]=ast.Name(name,ast.Load())
                                    else: setattr(container,key,ast.Name(name,ast.Load()))
                    statements.extend(additions)
                    statements.append(statement)
                setattr(node,field,statements)
        return super().visit(node)
for relative in ['tests/test_gateway.py','tests/test_streaming.py','tests/adversarial/conftest.py','tests/adversarial/test_fuzz_and_wire.py','tests/adversarial/test_privacy_routing.py']:
    file=root/relative
    target=backup/relative
    original=(target if target.exists() else file).read_text(encoding='utf-8')
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists(): target.write_text(original,encoding='utf-8')
    tree=ast.parse(original)
    assertions=[ast.dump(n) for n in ast.walk(tree) if isinstance(n,ast.Assert)]
    tree=AsyncMocks().visit(tree)
    ast.fix_missing_locations(tree)
    changed=ast.unparse(tree)+'\n'
    assert assertions==[ast.dump(n) for n in ast.walk(ast.parse(changed)) if isinstance(n,ast.Assert)],relative
    file.write_text(changed,encoding='utf-8')
