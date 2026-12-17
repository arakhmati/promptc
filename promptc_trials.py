"""Portable examples, seeded properties and differential checks on JSON values."""
import ast
import copy
import importlib.util
import json
import math
import operator
from pathlib import Path
import random
import re
import subprocess
import sys


def _shape(x):
    if not isinstance(x, list):
        return ()
    dims = {_shape(v) for v in x}
    if len(dims) > 1:
        raise ValueError("Ragged result")
    return (len(x),) + next(iter(dims), ())


def _flat(x):
    if isinstance(x, list):
        for item in x:
            yield from _flat(item)
    else:
        yield x


_CALLS = {"shape": _shape, "len": len, "abs": abs, "sum": lambda a: sum(_flat(a)),
          "minimum": lambda a: min(_flat(a)), "maximum": lambda a: max(_flat(a)),
          "mask": lambda a, v: [x == v for x in _flat(a)],
          "reverse": lambda a: a[::-1]}
_OPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.GtE: operator.ge, ast.Gt: operator.gt,
        ast.Lt: operator.lt, ast.LtE: operator.le, ast.Add: operator.add, ast.Sub: operator.sub,
        ast.Mult: operator.mul}


def expression(text, values):
    """Interpret a deliberately small grammar. No eval, attributes or dynamic calls."""
    def visit(node):
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (float, int, str, bool):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -visit(node.operand)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _OPS:
            return _OPS[type(node.ops[0])](visit(node.left), visit(node.comparators[0]))
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            if node.func.id in _CALLS:
                return _CALLS[node.func.id](*(visit(arg) for arg in node.args))
        raise ValueError(f"Unsupported property expression: {text}")
    return visit(ast.parse(text, mode="eval").body)


def parse_suite(text):
    lines = [s.rstrip() for s in text.splitlines() if s.strip()]
    header = re.fullmatch(r"(Tests|Benchmark): (\w+)\.(\w+)", lines[0])
    if not header:
        raise ValueError("Expected Tests or Benchmark for module.function")
    kind, name, function = header.groups()
    result = {"kind": kind.lower(), "module": name, "function": function}
    i = 1

    def fields(section, raw=False):
        nonlocal i
        if i >= len(lines) or lines[i] != f"  {section}:":
            raise ValueError(f"Expected {section}")
        i += 1
        values = {}
        while i < len(lines) and lines[i].startswith("    "):
            key, sep, value = lines[i][4:].partition(": ")
            if not sep or not key.isidentifier() or key in values:
                raise ValueError(f"Invalid {section} entry {lines[i]}")
            values[key] = value if raw else json.loads(value)
            i += 1
        return values

    while i < len(lines) and (option := re.fullmatch(r"(Seed|Trials|Reference): (.+)", lines[i])):
        key, value = option.groups()
        key = key.lower()
        if key in result:
            raise ValueError(f"Duplicate {key}")
        if key == "reference" and value != f"{name}.reference.py":
            raise ValueError(f"Expected {name}.reference.py")
        result[key] = value if key == "reference" else int(value)
        i += 1
    if not 1 <= result.get("trials", 20) <= 10000:
        raise ValueError("Expected 1 to 10000 trials")
    if kind == "Benchmark":
        result["inputs"] = fields("Inputs", True)
        result["performance"] = fields("Performance")
    if i < len(lines) and lines[i] == "  Accuracy:":
        acc = result["accuracy"] = fields("Accuracy")
        if acc.keys() - {"absolute", "relative"} or any(
                type(v) not in (float, int) or not math.isfinite(v) or v < 0 for v in acc.values()):
            raise ValueError("Expected finite nonnegative tolerances")
    if kind == "Benchmark":
        result["explore"] = fields("Explore") if i < len(lines) else {}
        if i != len(lines):
            raise ValueError("Unexpected benchmark section")
        return result
    cases = result["cases"] = []
    while i < len(lines):
        match = re.fullmatch(r'(Property|Example) "(.+)":', lines[i])
        if not match:
            raise ValueError(f"Invalid case at {lines[i]}")
        i += 1
        case = {"name": match[2]}
        if match[1] == "Example":
            case.update(given=fields("Given"), expect=fields("Expect"))
            if set(case["expect"]) != {"result"}:
                raise ValueError("Specify the expected result")
        else:
            case["generators"] = fields("For any", True)
            if i >= len(lines) or lines[i] != "  Expect:":
                raise ValueError("Expected property assertions")
            i += 1
            case["assertions"] = []
            while i < len(lines) and lines[i].startswith("    "):
                case["assertions"].append(lines[i].strip())
                i += 1
            if not case["assertions"]:
                raise ValueError("Empty property")
        cases.append(case)
    if not cases:
        raise ValueError("No tests supplied")
    return result


def generate(inputs, rng):
    dimensions = {}
    def value(text):
        match = re.fullmatch(r"(tensor|integer|list)\(([^()]+)\)", text)
        if not match:
            return json.loads(text)
        kind, arg = match.groups()
        parts = [p.strip() for p in arg.split(",")]
        if len(parts) < 2:
            raise ValueError(f"Invalid generator {text}")
        lo, hi = map(int, parts[:2])
        if kind == "integer" and len(parts) == 2:
            return rng.randint(lo, hi)
        if kind == "list" and len(parts) == 3:
            return [rng.randint(lo, hi) for _ in range(rng.randint(0, int(parts[2])))]
        if kind != "tensor" or len(parts) < 3:
            raise ValueError(f"Invalid generator {text}")
        shape = []
        for dim in parts[2:]:
            if dim.isidentifier():
                if dim not in dimensions:
                    dimensions[dim] = rng.randint(1, 16)
                shape.append(dimensions[dim])
            else:
                shape.append(int(dim))
        if min(shape) < 1 or math.prod(shape) > 4194304 or len(shape) > 8:
            raise ValueError("Invalid generator shape")
        def fill(index):
            return (rng.randint(lo, hi) if index == len(shape) else
                    [fill(index + 1) for _ in range(shape[index])])
        return fill(0)
    return {key: value(item) for key, item in inputs.items()}


def cases(suite):
    rng = random.Random(suite.get("seed", 0))
    for case in suite["cases"]:
        if "given" in case:
            yield case, copy.deepcopy(case["given"])
        else:
            for _ in range(suite.get("trials", 20)):
                yield case, generate(case["generators"], rng)


def equivalent(actual, expected, accuracy):
    if isinstance(expected, (list, tuple)):
        return (isinstance(actual, (list, tuple)) and len(actual) == len(expected)
                and all(equivalent(a, b, accuracy) for a, b in zip(actual, expected)))
    if isinstance(expected, dict):
        return (isinstance(actual, dict) and actual.keys() == expected.keys()
                and all(equivalent(actual[k], v, accuracy) for k, v in expected.items()))
    if type(expected) in (float, int) and type(actual) in (float, int):
        if not accuracy or not any(accuracy.values()):
            return actual == expected
        return math.isclose(actual, expected, rel_tol=accuracy.get("relative", 0),
                            abs_tol=accuracy.get("absolute", 0))
    return type(actual) is type(expected) and actual == expected


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj


def validate_suite(suite, tree, path):
    if path.name != suite["module"] + (".test.prompt" if suite["kind"] == "tests" else ".bench.prompt"):
        raise ValueError(f"Suite filename does not match module: {path}")
    if suite["function"] not in tree["functions"]:
        raise ValueError(f"Unknown function in {path}")
    fn = tree["functions"][suite["function"]]
    if "reference" in suite and not path.with_name(suite["reference"]).is_file():
        raise ValueError(f"Missing reference for {path}")
    if "cases" in suite:
        inputs = [c["given"] if "given" in c else generate(c["generators"], random.Random(0))
                  for c in suite["cases"]]
    else:
        inputs = [generate(suite["inputs"], random.Random(0))]
    if any(set(item) != set(fn["inputs"]) for item in inputs):
        raise ValueError(f"Expected inputs {list(fn['inputs'])} in {path}")
    return fn


def exercise(suite, path, fn, invoke):
    reference = (getattr(load(path.with_name(suite["reference"]), "_reference"), suite["function"])
                 if "reference" in suite else None)
    accuracy = suite.get("accuracy", {})
    count = 0
    for case, given in cases(suite):
        original = copy.deepcopy(given)
        try:
            result = invoke(**given)
            if fn.get("pure") and original != given:
                raise ValueError("Mutated input")
            if reference:
                expected = reference(**original)
                if not equivalent(result, expected, accuracy):
                    raise ValueError(f"Disagrees with reference: got {result!r}, expected {expected!r}")
            if "expect" in case and not equivalent(result, case["expect"]["result"], accuracy):
                raise ValueError(f"Expected {case['expect']['result']}, got {result}")
            for assertion in case.get("assertions", []):
                if expression(assertion, {**original, "result": result}) is not True:
                    raise ValueError(f"Failed {assertion}")
        except Exception as exc:
            raise ValueError(f"{case['name']} case {count+1}, seed {suite.get('seed', 0)}: {original}: {exc}") from exc
        count += 1
    return count


def run(candidate, target, suite_path, tree):
    suite = parse_suite(suite_path.read_text(encoding="utf-8"))
    fn = validate_suite(suite, tree, suite_path)
    if target == "Python":
        sys.path.insert(0, str(candidate.parent))
        module = load(candidate, candidate.name.split(".")[0])
        invoke = getattr(module, suite["function"])
    else:
        from promptc import object_input
        def invoke(**data):
            result = subprocess.check_output([str(candidate)], input=object_input(fn, data),
                                             text=True, timeout=30)
            return json.loads(result)
    count = exercise(suite, suite_path, fn, invoke)
    print(f"Passed {count} structured cases for {target} {suite['module']}.{suite['function']}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), json.load(sys.stdin))
