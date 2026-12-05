"""Bounded interpreter for loop-free integer functions. No eval, exec or imported model code."""
import ast
import operator
import re

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod}
CMP={ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,ast.Eq:operator.eq,ast.NotEq:operator.ne}
NODES=(ast.Assign,ast.If,ast.Return,ast.Name,ast.Load,ast.Store,ast.Constant,ast.IfExp,ast.BinOp,ast.UnaryOp,ast.USub,ast.UAdd,ast.Not,ast.Compare,ast.BoolOp,ast.And,ast.Or,ast.Call,*OPS,*CMP)

def parse(text):
    text=text.strip()
    fence=chr(96)*3
    if text.startswith(fence) and text.endswith(fence):
        text=text[3:-3].strip()
        if text.startswith("python"): text=text[6:].lstrip()
    if len(text)>8192: raise ValueError("Source too long")
    tree=ast.parse(text)
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        raise ValueError("One function only")
    f=tree.body[0]
    a=f.args
    if f.name!="transform" or f.decorator_list or f.returns or f.type_params or [x.arg for x in a.args]!=["x"] or a.posonlyargs or a.kwonlyargs or a.defaults or a.vararg or a.kwarg or a.args[0].annotation:
        raise ValueError("Expected def transform(x)")
    nodes=[n for s in f.body for n in ast.walk(s)]
    if len(nodes)>300: raise ValueError("AST size limit")
    names=set()
    for n in nodes:
        if not isinstance(n,NODES): raise ValueError("Disallowed syntax: "+type(n).__name__)
        if isinstance(n,ast.Name):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}",n.id): raise ValueError("Invalid local name")
            names.add(n.id)
        if isinstance(n,ast.Constant) and (type(n.value) is not int or abs(n.value)>10000):
            raise ValueError("Only bounded integer constants")
        if isinstance(n,ast.Assign) and (len(n.targets)!=1 or not isinstance(n.targets[0],ast.Name) or n.targets[0].id in ("x","abs")):
            raise ValueError("Assignment to one local variable only")
        if isinstance(n,ast.Call) and (not isinstance(n.func,ast.Name) or n.func.id!="abs" or len(n.args)!=1 or n.keywords):
            raise ValueError("Only abs(integer) call allowed")
        if isinstance(n,ast.Compare) and len(n.ops)!=1: raise ValueError("One comparison at a time")
    if len(names)>16: raise ValueError("Too many names")
    return f.body

def run(body,x):
    if type(x) is not int or abs(x)>10**6: raise ValueError("Invalid input")
    env={"x":x}
    budget=[1000]
    def tick():
        budget[0]-=1
        if budget[0]<0: raise ValueError("Step budget exhausted")
    def expr(n):
        tick()
        if isinstance(n,ast.Constant): v=n.value
        elif isinstance(n,ast.Name): v=env[n.id]
        elif isinstance(n,ast.BinOp): v=OPS[type(n.op)](expr(n.left),expr(n.right))
        elif isinstance(n,ast.UnaryOp):
            z=expr(n.operand)
            v=-z if isinstance(n.op,ast.USub) else +z if isinstance(n.op,ast.UAdd) else not z
        elif isinstance(n,ast.IfExp): v=expr(n.body if expr(n.test) else n.orelse)
        elif isinstance(n,ast.Compare): v=CMP[type(n.ops[0])](expr(n.left),expr(n.comparators[0]))
        elif isinstance(n,ast.BoolOp):
            v=expr(n.values[0])
            for z in n.values[1:]:
                if isinstance(n.op,ast.And) and not v or isinstance(n.op,ast.Or) and v: break
                v=expr(z)
        elif isinstance(n,ast.Call): v=abs(expr(n.args[0]))
        else: raise ValueError("Unsupported expression")
        if type(v) not in (int,bool) or abs(v)>10**12: raise ValueError("Numeric limit")
        return v
    def block(stmts):
        for s in stmts:
            tick()
            if isinstance(s,ast.Assign): env[s.targets[0].id]=expr(s.value)
            elif isinstance(s,ast.Return): return True,expr(s.value)
            elif isinstance(s,ast.If):
                returned,v=block(s.body if expr(s.test) else s.orelse)
                if returned: return True,v
            else: raise ValueError("Unsupported statement")
        return False,None
    done,value=block(body)
    if not done or type(value) is not int: raise ValueError("Expected integer return")
    return value
