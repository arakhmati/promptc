"""Check and evaluate scalar formulas without executing Python source."""
import ast
import math
import operator


_LIMIT = 2**53 - 1
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _round(value):
    # Math.round breaks ties upwards. Adding 0.5 first loses precision
    # just below a tie, for example at 0.49999999999999994.
    lower = math.floor(value)
    return lower + (value - lower >= 0.5)


_CALLS = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt,
          "floor": math.floor, "ceil": math.ceil, "round": _round}


def _number(value):
    if type(value) not in (int, float) or not -_LIMIT <= value <= _LIMIT:
        raise ValueError(f"Expected a finite formula number within ±{_LIMIT}")
    return value


def _parse(expression):
    """Validate once and return names and an evaluator for the allowed operations."""
    if (type(expression) is not str or not expression.strip() or not expression.isascii()
            or len(expression) > 2048 or "#" in expression):
        raise ValueError("Expected an ASCII formula of 1 to 2048 characters without comments")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError(f"Invalid formula syntax: {exc}") from exc

    pending = [(tree, 1)]
    size = 0
    while pending:
        node, depth = pending.pop()
        size += 1
        if size > 128 or depth > 32:
            raise ValueError("Formula exceeds 128 syntax nodes or 32 levels")
        pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))

    names = set()

    def visit(node):
        if isinstance(node, ast.Constant):
            value = _number(node.value)
            return lambda inputs: value
        if isinstance(node, ast.Name):
            if not node.id[0].isalpha() or node.id in _CALLS:
                raise ValueError(f"Invalid formula variable {node.id}")
            names.add(node.id)
            return lambda inputs: inputs[node.id]
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            function, args = _UNARY[type(node.op)], [node.operand]
        elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            function, args = _BINARY[type(node.op)], [node.left, node.right]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            name = node.func.id
            if name not in _CALLS:
                raise ValueError(f"Unknown formula function {name}")
            function, args = _CALLS[name], node.args
            if name in ("min", "max"):
                if len(args) < 2:
                    raise ValueError(f"{name} needs at least two arguments")
            elif len(args) != 1:
                raise ValueError(f"{name} needs one argument")
        else:
            raise ValueError(f"Unsupported formula syntax: {type(node).__name__}")
        operands = [visit(arg) for arg in args]
        return lambda inputs: _number(function(*(operand(inputs) for operand in operands)))

    evaluator = visit(tree.body)
    return names, evaluator


def variables(expression):
    """Validate a formula and list its inputs without evaluating it."""
    return _parse(expression)[0]


def evaluate(expression, inputs):
    """Compute a formula with exactly the declared numeric inputs."""
    names, compute = _parse(expression)
    if type(inputs) is not dict or any(type(name) is not str for name in inputs):
        raise ValueError("Expected a dictionary of formula inputs")
    missing, extra = names - inputs.keys(), inputs.keys() - names
    if missing or extra:
        raise ValueError(f"Wrong formula inputs: missing {sorted(missing)}, extra {sorted(extra)}")
    for value in inputs.values():
        _number(value)
    try:
        return compute(inputs)
    except (ArithmeticError, ValueError) as exc:
        raise ValueError(f"Formula arithmetic failed: {exc}") from exc
