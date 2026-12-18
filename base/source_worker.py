"""Check a small Python expression language in a bounded, offline child process.

The child parses committed text as data. It interprets only the operations below.
It never loads either revision as a module or runs Python bytecode from it.
"""
import ast
import json
import keyword
import operator
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


class SourceError(ValueError):
    """Only fixed diagnostics cross the worker boundary."""


MAX_BYTES = 16_384
MAX_NODES = 512
MAX_ARGS = 8
MAX_TABLE = 32
_ERRORS = {
    2: "Unsupported Python source. Use simple functions with scalar returns",
    3: "Keep all function signatures and untested functions unchanged",
    4: "A source check could not return a bounded scalar. Review both revisions",
}


def scalar(value):
    return value is None or type(value) is bool or (type(value) is int and -2**31 <= value < 2**31)


def _name(name):
    return (type(name) is str and len(name) <= 128 and name.isascii()
            and name.isidentifier() and not keyword.iskeyword(name) and name != "__debug__")


def check_sources(before: bytes, after: bytes, cases: list[dict], *,
                  preview=False) -> list[tuple[bool, bool]]:
    """Return baseline and candidate matches in case order. Errors are never failed tests."""
    if (type(preview) is not bool or type(cases) is not list or not 1 <= len(cases) <= 64
            or any(type(raw) is not bytes or len(raw) > MAX_BYTES for raw in (before, after))):
        raise SourceError("Use 1 to 64 tests and Python files up to 16 KiB")
    tests = []
    for case in cases:
        if (type(case) is not dict or not _name(case.get("function"))
                or type(case.get("args")) is not list or len(case["args"]) > MAX_ARGS
                or not all(map(scalar, case["args"])) or not scalar(case.get("equals", ...))):
            raise SourceError("Check function names, argument counts and scalar values")
        tests.append((case["function"], case["args"], case["equals"]))
    try:
        request = json.dumps([before.decode("utf-8"), after.decode("utf-8"), tests, preview])
        with TemporaryDirectory() as empty:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve())],
                cwd=empty, env={k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ},
                input=request.encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=3)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise SourceError("Python checks require UTF-8 source and a working local interpreter") from None
    if proc.returncode:
        raise SourceError(_ERRORS.get(proc.returncode, "Python source worker did not finish"))
    bits = proc.stdout.removeprefix(b"checked:")
    if (bits == proc.stdout or len(bits) != (0 if preview else 2 * len(tests))
            or not set(bits) <= set(b"01")):
        raise SourceError("Incomplete Python test results")
    results = bits.decode("ascii")
    return [(a == "1", b == "1") for a, b in zip(results[::2], results[1::2])]


class _ScopeError(Exception):
    pass


_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}
_COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
            ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Is: operator.is_, ast.IsNot: operator.is_not}
_HELPERS = {"abs": abs, "min": min, "max": max}
_ALLOWED = (ast.IfExp, ast.BoolOp, ast.And, ast.Or, ast.Name, ast.Load, ast.Constant, ast.Call,
            ast.Subscript, ast.Tuple, ast.In, ast.NotIn,
            ast.BinOp, ast.UnaryOp, ast.Compare, *_BINARY, *_UNARY, *_COMPARE)


def _annotation(node, module_names):
    """Check metadata as syntax only. Never resolve names or evaluate annotations."""
    match node:
        case None | ast.Constant(value=None):
            return
        case ast.BinOp(left=left, op=ast.BitOr(), right=ast.Constant(value=None)):
            node = left
        case ast.BinOp(left=ast.Constant(value=None), op=ast.BitOr(), right=right):
            node = right
    if type(node) is not ast.Name or node.id not in {"int", "bool"} or node.id in module_names:
        raise ValueError


def _literal_table(node):
    """A table may only be consumed in place. No dynamic entries or nested tables."""
    if type(node) is not ast.Tuple or not 1 <= len(node.elts) <= MAX_TABLE:
        raise ValueError
    for item in node.elts:
        # The normal expression pass checks scalar types and signed integer bounds.
        if type(item) is ast.Constant:
            continue
        if not (type(item) is ast.UnaryOp and type(item.op) in (ast.USub, ast.UAdd)
                and type(item.operand) is ast.Constant and type(item.operand.value) is int):
            raise ValueError
    return node


def _expression(expr, bound, helpers):
    # Track exceptions by node identity, independent of AST traversal order.
    negated, callees, tables = set(), set(), set()
    for node in ast.walk(expr):
        if type(node) not in _ALLOWED:
            raise ValueError
        # Python represents -2147483648 with a unary minus and an unsigned literal.
        if type(node) is ast.UnaryOp and type(node.op) is ast.USub:
            negated.add(node.operand)
        if type(node) is ast.Subscript:
            tables.add(_literal_table(node.value))
        if type(node) is ast.Compare:
            for op, right in zip(node.ops, node.comparators):
                if type(op) in (ast.In, ast.NotIn):
                    if right is not node.comparators[-1]:
                        raise ValueError  # A chain would reuse the tuple as a scalar.
                    tables.add(_literal_table(right))
        if type(node) is ast.Call:
            if type(node.func) is not ast.Name or node.func.id not in helpers or node.keywords:
                raise ValueError
            count = len(node.args)
            valid_count = count == 1 if node.func.id == "abs" else 2 <= count <= MAX_ARGS
            if not valid_count:
                raise ValueError
            callees.add(node.func)
    for node in ast.walk(expr):
        if type(node) is ast.Tuple and node not in tables:
            raise ValueError
        if type(node) is ast.Name and node not in callees and node.id not in bound:
            raise ValueError
        if (type(node) is ast.Constant and not scalar(node.value)
                and not (node in negated and type(node.value) is int and node.value == 2**31)):
            raise ValueError
        if type(node) is ast.Compare:
            for op, right in zip(node.ops, node.comparators):
                if (type(op) in (ast.Is, ast.IsNot) and
                        not (type(right) is ast.Constant and type(right.value) in (bool, type(None)))):
                    raise ValueError


def _block(block, bound, helpers):
    """Return names bound on every continuing path, or None if all paths return."""
    for stmt in block:
        if bound is None:
            raise ValueError  # Unreachable statement.
        match stmt:
            case ast.Return(value=value) if value is not None:
                _expression(value, bound, helpers)
                bound = None
            case (ast.Assign(targets=[ast.Name(id=name)], value=value) |
                  ast.AnnAssign(target=ast.Name(id=name), simple=1, value=value)):
                if value is None or not _name(name):
                    raise ValueError
                _expression(value, bound, helpers)
                bound = bound | {name}
            case ast.If(test=test, body=yes, orelse=no):
                _expression(test, bound, helpers)
                left = _block(yes, bound, helpers)
                right = _block(no, bound, helpers)
                if left is None:
                    bound = right
                elif right is None:
                    bound = left
                else:
                    bound = left & right
            case _:
                raise ValueError
    return bound


def _functions(source):
    # An encoding cookie could make Python read different text from the reviewed UTF-8.
    header = re.split(r"\r\n?|\n", source, maxsplit=2)[:2]
    if any(re.match(r"^[ \t\f]*#.*?coding[:=]", line) for line in header):
        raise ValueError
    tree = ast.parse(source)
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise ValueError
    module_names = {fn.name for fn in tree.body if type(fn) is ast.FunctionDef}
    if "__builtins__" in module_names:
        raise ValueError  # Defining this global can replace built-in name resolution.
    functions = {}
    for fn in tree.body:
        if (type(fn) is not ast.FunctionDef or fn.name in functions or not _name(fn.name)
                or fn.decorator_list or getattr(fn, "type_params", None)):
            raise ValueError
        a = fn.args
        names = [arg.arg for arg in a.args]
        if (a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.posonlyargs
                or len(names) > MAX_ARGS or len(set(names)) != len(names)
                or not all(map(_name, names))):
            raise ValueError
        _annotation(fn.returns, module_names)
        # Even a later assignment makes a helper name local throughout the function.
        local = set(names)
        for node in ast.walk(fn):
            if type(node) in (ast.arg, ast.AnnAssign):
                _annotation(node.annotation, module_names)
            if type(node) is ast.Name and type(node.ctx) is ast.Store:
                local.add(node.id)
        if _block(fn.body, set(names), _HELPERS.keys() - module_names - local) is not None:
            raise ValueError
        functions[fn.name] = fn
    return functions


def _signature(fn):
    return ast.dump(fn.args), ast.dump(fn.returns) if fn.returns else None


def _value(node, env):
    def read(part):
        return _value(part, env)

    match node:
        case ast.Name(id=name):
            return env[name]
        case ast.Constant(value=value):
            return value
        case ast.IfExp(test=test, body=yes, orelse=no):
            return read(yes if read(test) else no)
        case ast.BoolOp(op=op, values=values):
            for term in values:
                value = read(term)
                if bool(value) == isinstance(op, ast.Or):
                    break
            return value
        case ast.Subscript(value=ast.Tuple(elts=items), slice=index):
            offset = read(index)
            if type(offset) is not int or not -len(items) <= offset < len(items):
                raise ValueError
            return read(items[offset])
        case ast.Compare(left=left, ops=ops, comparators=terms):
            previous = read(left)
            for op, term in zip(ops, terms):
                if type(op) in (ast.In, ast.NotIn):
                    # Validation guarantees that this comparison ends the chain.
                    found = any(previous == read(item) for item in term.elts)
                    return found if type(op) is ast.In else not found
                value = read(term)
                if not _COMPARE[type(op)](previous, value):
                    return False
                previous = value
            return True
        case ast.UnaryOp(op=op, operand=term):
            value = _UNARY[type(op)](read(term))
        case ast.BinOp(left=left, op=op, right=right):
            value = _BINARY[type(op)](read(left), read(right))
        case ast.Call(func=ast.Name(id=name), args=args):
            values = [read(arg) for arg in args]
            if not all(type(v) is int for v in values):
                raise ValueError
            value = _HELPERS[name](*values)
        case _:
            raise ValueError
    if not scalar(value):
        raise OverflowError
    return value


_CONTINUE = object()  # None is a valid explicit return.


def _run(block, env):
    for stmt in block:
        match stmt:
            case ast.Return(value=value):
                return _value(value, env)
            case (ast.Assign(targets=[ast.Name(id=name)], value=value) |
                  ast.AnnAssign(target=ast.Name(id=name), value=value)):
                env[name] = _value(value, env)
            case ast.If(test=test, body=yes, orelse=no):
                result = _run(yes if _value(test, env) else no, env)
                if result is not _CONTINUE:
                    return result
            case _:
                raise ValueError
    return _CONTINUE


def _worker():
    try:
        before, after, cases, preview = json.load(sys.stdin.buffer)
        base, candidate = _functions(before), _functions(after)
        tested = {name for name, _, _ in cases}
        if list(base) != list(candidate) or not tested <= base.keys():
            raise _ScopeError
        for name, fn in base.items():
            if (_signature(fn) != _signature(candidate[name])
                    or (name not in tested and ast.dump(fn) != ast.dump(candidate[name]))):
                raise _ScopeError
        if any(len(base[name].args.args) != len(inputs) for name, inputs, _ in cases):
            raise _ScopeError
    except _ScopeError:
        return 3
    except (ValueError, SyntaxError, RecursionError):
        return 2

    bits = []
    if not preview:
        try:
            for name, inputs, expected in cases:
                for functions in (base, candidate):
                    fn = functions[name]
                    args = (arg.arg for arg in fn.args.args)
                    result = _run(fn.body, dict(zip(args, inputs, strict=True)))
                    if not scalar(result):
                        raise ValueError
                    bits.append("1" if type(result) is type(expected) and result == expected else "0")
        except (ArithmeticError, TypeError, ValueError, RecursionError):
            return 4
    sys.stdout.buffer.write(b"checked:" + "".join(bits).encode("ascii"))
    return 0


if __name__ == "__main__":
    sys.exit(_worker())
