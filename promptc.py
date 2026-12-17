"""Parse .prompt specifications, run their examples, and pin target-specific snapshots."""

import argparse
import ast
from collections import deque
from dataclasses import asdict, dataclass
import hashlib
import importlib.util
import json
import keyword
import os
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import sys
import symtable
import tempfile
from urllib.request import Request, urlopen

# Isolated example processes use -I, so add only the trusted driver directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from promptc_project import Project, SLUG, TARGETS, legacy_targets, check_python
from promptc_api import check_python_api, interface, public_names, python_public_module
from promptc_types import BUILTIN_ARITY, validate

INSTRUCTION = """Implement the AST as one Python standard-library module.
Return raw source only. Preserve the declared names, fields, argument order
and behavior. Records must support keyword construction. Helpers are welcome.
Examples are illustrative calls, with partial expectations on the result.
A single record argument may have its fields written directly under given.
An expected key of result denotes the whole return value. Dotted keys select
fields. The runner supplies actual RNG objects for random generator inputs.
Avoid side effects on import."""

PURITY_INSTRUCTION = """For a function or method marked "pure": true, return a deterministic value based only on
its arguments and fixed constants. Never modify caller-owned data, access mutable
global state, or perform user I/O (including input, printing, files or UI).
Do not consult clocks, the environment or external randomness. This applies to
helpers too. Local scratch space and constructing new values are fine."""

IDENT = r"[A-Za-z_]\w*"


# Portable names are independent of the implementation's storage choices.
CONTAINERS = {"Queue": 1, "Stack": 1, "LinkedList": 1, "Deque": 1, "BinarySearchTree": 2}
ARITY = {**CONTAINERS, **BUILTIN_ARITY}
SPELLINGS = {
    "Python": ("int", "str", "bool", "list", "tuple", "Optional", "None"),
    "Rust": ("i64", "String", "bool", "Vec", "", "Option", "()"),
    "C++": ("std::int64_t", "std::string", "bool", "std::vector", "std::pair", "std::optional", "void"),
}


def split_types(text):
    """Split a sequence of names or types only at the outermost commas."""
    start = depth = 0
    for i, char in enumerate(text):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Unmatched ] in {text}")
        elif char == "," and not depth:
            yield text[start:i].strip()
            start = i + 1
    if depth:
        raise ValueError(f"Unmatched [ in {text}")
    yield text[start:].strip()


def parse_type(text):
    """Parse an explicit type expression. Free-form English fields stay strings."""
    m = re.fullmatch(rf"({IDENT}(?:\.{IDENT})*)(?:\[(.*)\])?", text.strip())
    if not m:
        raise ValueError(f"Invalid type {text!r}")
    name, inner = m.groups()
    args = [] if inner is None else [parse_type(t) for t in split_types(inner)]
    short = name.removeprefix("stl.")
    if short in ARITY and len(args) != ARITY[short]:
        raise ValueError(f"{name} expects {ARITY[short]} type argument(s)")
    return {"name": name, "arguments": args}


def spell_type(ref, target):
    names = dict(zip(("integer", "text", "boolean", "List", "Pair", "Optional", "none"), SPELLINGS[target]))
    names.update(dict(zip(("real", "Tuple", "Map", "Iterator", "any", "TypeOf"), {
        "Python": ("float", "tuple", "dict", "Iterator", "Any", "type"),
        "Rust": ("f64", "Vec", "std::collections::BTreeMap", "Iterator", "dyn Any", "TypeId"),
        "C++": ("double", "std::vector", "std::map", "iterator", "std::any", "std::type_index"),
    }[target])))
    name = ref["name"].removeprefix("stl.")
    args = [spell_type(item, target) for item in ref["arguments"]]
    if name == "Tuple" and target == "Python":
        return f"tuple[{args[0]}, ...]"
    if name == "Callable" and args:
        inputs = ", ".join(args[:-1])
        return {"Python": f"Callable[[{inputs}], {args[-1]}]",
                "Rust": f"impl Fn({inputs}) -> {args[-1]}",
                "C++": f"std::function<{args[-1]}({inputs})>"}[target]
    if target == "Rust" and name == "Pair":
        return "(" + ", ".join(args) + ")"
    base = names.get(name, name)
    if name in CONTAINERS:
        base = {"Python": "stl.", "Rust": "stl::", "C++": "promptc::"}[target] + base
    left, right = "[]" if target == "Python" else "<>"
    return base + (left + ", ".join(args) + right if args else "")


def parse(source):
    """Parse the declaration grammar. Behavior stays ordinary English."""
    lines = [(i, line.rstrip()) for i, line in enumerate(source.splitlines(), 1)
             if line.strip()]
    if not lines:
        raise ValueError("Empty prompt")
    pos = 1 if legacy_targets(source) else 0
    tree = {"structs": {}, "functions": {}}

    def peek():
        return lines[pos][1] if pos < len(lines) else None

    def error(reason):
        line = lines[pos][0] if pos < len(lines) else lines[-1][0] + 1
        return ValueError(f"Line {line}: {reason}")

    def take(header):
        nonlocal pos
        if peek() != header:
            raise error(f"Expected {header.strip()}")
        pos += 1

    def fields(indent, *, data=False, paths=False, owner=None):
        nonlocal pos
        values = {}
        key = IDENT + (rf"(?:\.{IDENT})*" if paths else "")
        while peek() and peek().startswith(" " * indent):
            if owner and peek().startswith(" " * indent + "Property "):
                break
            match = re.fullmatch(" " * indent + rf"({key}): +(.+)", peek())
            if not match:
                raise error("Expected an indented name and value")
            name, value = match.groups()
            if name in values:
                raise error(f"Duplicate field {name}")
            if data:
                try:
                    value = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise error(f"Example value for {name} must be JSON ({exc.msg})") from exc
            if owner:
                value = annotation(value, owner, name, default=True)
            values[name] = value
            pos += 1
        return values

    if peek() == "Module: library":
        tree["module"] = "library"
        pos += 1

    while peek() and peek().partition(":")[0] in ("Uses", "Requires", "Exports"):
        header, _, content = peek().partition(":")
        names = [item.strip() for item in content.split(",")]
        if any(not re.fullmatch(IDENT, n) or keyword.iskeyword(n) for n in names):
            raise error(f"Expected names in {header}")
        if len(names) != len(set(names)) or header.lower() in tree:
            raise error(f"Duplicate {header}")
        tree[header.lower()] = names
        pos += 1

    def behavior(name):
        nonlocal pos
        take("  Behavior:")
        body = []
        while peek() and peek().startswith("    "):
            if body and lines[pos][0] > lines[pos - 1][0] + 1:
                body.append("")
            body.append(peek()[4:])
            pos += 1
        if not body:
            raise error(f"Missing behavior in {name}")
        return "\n".join(body)

    def examples(name):
        nonlocal pos
        examples = []
        if peek() == "  Examples:":
            pos += 1
            while peek() == "    Given:":
                pos += 1
                given = fields(6, data=True)
                take("    Expect:")
                expect = fields(6, data=True, paths=True)
                if not expect:
                    raise error(f"Expected at least one result in {name}")
                examples.append({"given": given, "expect": expect})
            if not examples:
                raise error(f"Missing Given and Expect in {name}")
        return examples

    def annotation(value, owner=None, key=None, default=False):
        if owner:
            value, _, note = value.partition("  #")
            if note:
                tree.setdefault("notes", {}).setdefault(owner, {})[key] = note.strip()
            if default and " = " in value:
                value, raw = value.split(" = ", 1)
                tree.setdefault("defaults", {}).setdefault(owner, {})[key] = json.loads(raw)
            value = value.strip()
        # Standalone generic types have a structural representation as well as
        # their readable spelling. Ordinary descriptions remain unrestricted.
        if re.fullmatch(rf"{IDENT}(?:\.{IDENT})*\[.*\]", value):
            tree.setdefault("type_refs", {})[value] = parse_type(value)
        return value

    def methods():
        nonlocal pos
        take("  Methods:")
        result = {}
        while (peek() or "").startswith("    "):
            match = re.fullmatch(rf"    (Pure )?({IDENT})\((.*)\) -> (.+)", peek())
            if not match:
                raise error("Expected a method signature")
            pure, method, parameters, returns = match.groups()
            if method in result:
                raise error(f"Duplicate method {method}")
            inputs = {}
            for param in split_types(parameters) if parameters else ():
                key, _, value = param.partition(":")
                if not re.fullmatch(IDENT, key) or key in inputs or not value.strip():
                    raise error(f"Invalid method parameter {param}")
                inputs[key] = annotation(value.strip())
            result[method] = {"inputs": inputs, "returns": annotation(returns)}
            if pure:
                result[method]["pure"] = True
            pos += 1
        return result

    def declare(name):
        if any(name in tree.get(g, {}) for g in ("types", "structs", "functions", "variables", "constants")):
            raise error(f"Duplicate declaration {name}")

    while peek():
        val = re.fullmatch(rf"(Variable|Constant) ({IDENT}): (.+)", peek())
        if val:
            kind, name, raw = val.groups()
            declare(name)
            typ, sep, init = raw.partition(" = ")
            item = {"type": annotation(typ)}
            if sep:
                item["value"] = json.loads(init)
            elif kind == "Constant":
                raise error(f"Missing constant value for {name}")
            tree.setdefault(kind.lower() + "s", {})[name] = item
            pos += 1
            continue
        head = re.fullmatch(rf"(Class|Type|Struct|Function|Pure Function) ({IDENT})(?:\[([^]]+)\])?:", peek())
        if not head:
            raise error("Expected a public declaration")
        kind, name, params = head.groups()
        params = [p.strip() for p in params.split(",")] if params else []
        if len(set(params)) != len(params) or any(not re.fullmatch(IDENT, p) for p in params):
            raise error("Expected distinct type parameters")
        declare(name)
        pos += 1
        if kind in ("Type", "Class"):
            public_fields = {}
            if peek() == "  Fields:":
                pos += 1
                public_fields = fields(4, owner=name)
            item = {"parameters": params, "behavior": behavior(name), "methods": methods(),
                    "examples": examples(name)}
            if public_fields:
                item["fields"] = public_fields
            if kind == "Class":
                item["kind"] = "class"
            for case in item["examples"]:
                ref = parse_type(case["given"].get("type", name))
                if ref["name"] != name or len(ref["arguments"]) != len(params):
                    raise error(f"Expected a concrete {name} in the example")
            tree.setdefault("types", {})[name] = item
            continue
        if kind == "Struct":
            tree["structs"][name] = fields(2, owner=name)
            while (peek() or "").startswith("  Property "):
                prop, _, kind_text = peek()[11:].partition(": ")
                properties = tree.setdefault("properties", {}).setdefault(name, {})
                if (not re.fullmatch(IDENT, prop) or not kind_text or prop in properties
                        or prop in tree["structs"][name]):
                    raise error(f"Invalid or duplicate property in {name}")
                properties[prop] = annotation(kind_text, name, prop)
                pos += 1
            if params:
                tree.setdefault("struct_parameters", {})[name] = params
            continue
        take("  Inputs:")
        inputs = fields(4, owner=name)
        if not peek() or not peek().startswith("  Returns: "):
            raise error(f"Missing Returns in {name}")
        returns = annotation(peek().split(": ", 1)[1].strip(), name, "returns")
        pos += 1
        fn = {"inputs": inputs, "returns": returns, "behavior": behavior(name), "examples": examples(name)}
        if kind == "Pure Function":
            fn["pure"] = True
        if params:
            fn["parameters"] = params
        tree["functions"][name] = fn
    return tree


class _Draws:
    """A finite sequence of indices for choice() and values for random()."""

    def __init__(self, data):
        self.choices = deque(data.get("choices", []))
        self.draws = deque(data.get("draws", []))

    def choice(self, items):
        if not self.choices:
            raise ValueError("unexpected call to rng.choice")
        return items[self.choices.popleft()]

    def random(self):
        if not self.draws:
            raise ValueError("unexpected call to rng.random")
        return self.draws.popleft()


def _arguments(module, structs, inputs, given, defaults=None):
    scripted = []

    def make(kind, value):
        base, _, inner = kind.partition("[")
        if base in structs:
            record = {field: make(structs[base][field], v) for field, v in value.items()}
            return getattr(module, base)(**record)
        if inner:
            types = list(split_types(inner[:-1]))
            if base in ("List", "Tuple", "Pair"):
                items = [make(types[i if base == "Pair" else 0], v) for i, v in enumerate(value)]
                return items if base == "List" else tuple(items)
            if base == "Optional":
                return None if value is None else make(types[0], value)
            if base == "Map":
                return {(json.loads(k) if types[0] in ("integer", "boolean", "real") else k):
                        make(types[1], item) for k, item in value.items()}
        if kind in ("random generator", "Random"):
            if "seed" in value:
                return Random(value["seed"])
            rng = _Draws(value)
            scripted.append(rng)
            return rng
        if isinstance(value, list) and kind.startswith(("tuple", "immutable ")):
            def freeze(item):
                return tuple(map(freeze, item)) if isinstance(item, list) else item
            return freeze(value)
        return value

    if len(inputs) == 1:
        key, kind = next(iter(inputs.items()))
        if kind.partition("[")[0] in structs and key not in given and (given or key not in (defaults or {})):
            given = {key: given}
    given = {**(defaults or {}), **given}
    if given.keys() != inputs.keys():
        raise ValueError(f"expected inputs {list(inputs)}, got {list(given)}")
    return [make(t, given[k]) for k, t in inputs.items()], scripted


def _select(result, path):
    value = result
    if path != "result":
        for field in path.split("."):
            value = value[field] if isinstance(value, dict) else getattr(value, field)
    return json.loads(json.dumps(value, default=asdict))


class _NoConsole:
    """Catch indirect console access while a pure example runs in the child."""

    def __getattr__(self, name):
        raise ValueError(f"Pure Function attempted console I/O ({name})")


def _call_example(func, args, pure):
    if not pure:
        return func(*args)
    streams = sys.stdin, sys.stdout, sys.stderr
    try:
        sys.stdin = sys.stdout = sys.stderr = _NoConsole()
        return func(*args)
    finally:
        sys.stdin, sys.stdout, sys.stderr = streams


def _run_examples(tree, candidate):
    """Run inside a child interpreter. The example data is never evaluated as code."""
    sys.dont_write_bytecode = True
    if tree.get("uses"):
        sys.path.insert(0, str(candidate.resolve().parent))
    extension = candidate.suffix in (".so", ".pyd")
    module_name = candidate.name.split(".")[0] if extension else "_promptc_candidate"
    spec = importlib.util.spec_from_file_location(module_name, candidate)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    count = 0
    for name, fn in tree["functions"].items():
        for i, case in enumerate(fn["examples"], 1):
            try:
                args, scripts = _arguments(module, tree["structs"], fn["inputs"], case["given"],
                                           tree.get("defaults", {}).get(name))
                result = _call_example(getattr(module, name), args, fn.get("pure"))
                for path, expected in case["expect"].items():
                    actual = _select(result, path)
                    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
                        raise ValueError(f"{path}: expected {expected!r}, got {actual!r}")
                if any(s.choices or s.draws for s in scripts):
                    raise ValueError("unused scripted random values")
            except Exception as exc:
                raise ValueError(f"{name} example {i}: {exc}") from exc
            count += 1
    for name, decl in tree.get("types", {}).items():
        for i, case in enumerate(decl["examples"], 1):
            try:
                instance = getattr(module, name)()
                for call, expected in zip(case["given"]["calls"], case["expect"]["results"], strict=True):
                    method, *args = call
                    spec = decl["methods"][method]
                    result = _call_example(getattr(instance, method), args, spec.get("pure"))
                    if json.dumps(_select(result, "result"), sort_keys=True) != json.dumps(expected, sort_keys=True):
                        raise ValueError(f"{method}: expected {expected!r}, got {result!r}")
            except Exception as exc:
                raise ValueError(f"{name} example {i}: {exc}") from exc
            count += 1
    print(f"Passed {count} examples for {candidate.name}", flush=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


_USER_STATE = {
    "sys.stdin", "sys.stdout", "sys.stderr", "sys.argv", "os.environ",
    "sys.__stdin__", "sys.__stdout__", "sys.__stderr__",
}
_EFFECTS = {
    "input", "print", "open", "builtins.input", "builtins.print", "builtins.open",
    "globals", "builtins.globals", "os.read", "os.write", "os.getenv", "os.putenv", "getpass.getpass",
    "time.time", "time.monotonic", "datetime.datetime.now", "datetime.date.today",
}
_FILE_CALLS = (".open", ".read_text", ".read_bytes", ".write_text", ".write_bytes")
_EFFECTFUL_METHODS = {
    "push", "push_front", "push_back", "pop_front", "pop_back", "enqueue", "dequeue",
    "appendleft", "popleft", "append", "extend", "insert", "remove", "reverse", "sort", "pop", "clear",
    "update", "setdefault", "popitem", "add", "discard", "difference_update",
    "intersection_update", "symmetric_difference_update", "__setitem__", "__delitem__",
    "read", "readline", "readlines", "write", "writelines",
    "random", "randint", "randrange", "choice", "choices", "sample", "shuffle", "seed",
}


def _imports(body):
    for node in body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.partition(".")[0]
                yield alias.asname or root, alias.name if alias.asname else root
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield alias.asname or alias.name, f"{node.module}.{alias.name}"


def _root(node):
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _mutable_literals(body):
    for node in body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        if isinstance(node.value, (ast.List, ast.Dict, ast.Set)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            yield from (target.id for target in targets if isinstance(target, ast.Name))


def _check_purity(module, symbols, declarations, pure, filename, variables):
    """Diagnose obvious effects in marked Python functions and their direct local calls."""
    scopes = {scope.get_name(): scope for scope in symbols.get_children()}
    imports = dict(_imports(module.body))
    mutable = set(_mutable_literals(module.body)) | variables
    pending = [((name,), frozenset(fn["inputs"])) for name, fn in pure.items()]
    seen = set()
    while pending:
        path, borrowed = pending.pop()
        name = path[-1]
        if (name, borrowed) in seen:
            continue
        seen.add((name, borrowed))
        fn = declarations[name]
        scope = scopes[name]
        local = set(scope.get_locals())
        external = set(symbols.get_identifiers()).difference(local) | set(scope.get_globals())
        external.update(borrowed)
        aliases = {key: value for key, value in imports.items() if key not in local}
        aliases.update(_imports(fn.body))

        def qualified(node):
            if isinstance(node, ast.Name):
                return aliases.get(node.id, node.id if node.id not in local else "")
            if isinstance(node, ast.Attribute):
                return qualified(node.value) + "." + node.attr
            return ""

        def protected(node):
            return _root(node) in external

        def reject(node, effect):
            raise ValueError(f"{filename}:{node.lineno}: Pure Function {' -> '.join(path)}: {effect}")

        for statement in fn.body:
            for node in ast.walk(statement):
                if isinstance(node, ast.Global):
                    reject(node, "uses global state " + ", ".join(node.names))
                if isinstance(node, (ast.Name, ast.Attribute)):
                    ref = qualified(node)
                    if ref in _USER_STATE or ref in mutable:
                        reject(node, f"reads or writes external state {ref}")
                if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del)):
                    if protected(node):
                        reject(node, f"modifies {_root(node)}")
                if not isinstance(node, ast.Call):
                    continue
                call = qualified(node.func)
                seeded = call == "random.Random" and node.args and not (
                    isinstance(node.args[0], ast.Constant) and node.args[0].value is None)
                if call in _EFFECTS or call.endswith(_FILE_CALLS) or (call.startswith("random.") and not seeded):
                    reject(node, f"calls {ast.unparse(node.func)}()")
                if call in ("setattr", "delattr") and node.args and protected(node.args[0]):
                    reject(node, f"modifies {_root(node.args[0])}")
                if isinstance(node.func, ast.Attribute) and protected(node.func.value):
                    if node.func.attr in _EFFECTFUL_METHODS:
                        reject(node, f"calls {ast.unparse(node.func)}()")
                helper = declarations.get(call)
                if isinstance(helper, ast.FunctionDef):
                    # A helper can mutate private scratch space allocated by its caller.
                    params = helper.args.posonlyargs + helper.args.args
                    args = zip((arg.arg for arg in params), node.args)
                    passed = {key for key, value in args if protected(value)}
                    passed.update(kw.arg for kw in node.keywords if kw.arg and protected(kw.value))
                    pending.append((path + (call,), frozenset(passed)))

            # Track simple aliases in straight-line code. Rebinding a parameter to
            # a fresh list lets a function sort its copy without touching the input.
            if isinstance(statement, ast.Assign):
                value = statement.value
                for target in statement.targets:
                    if not isinstance(target, ast.Name):
                        continue
                    if protected(value):
                        external.add(target.id)
                    elif isinstance(value, ast.Call) and qualified(value.func) in ("list", "dict", "set", "sorted"):
                        external.discard(target.id)


def check(code, tree, filename="<generated>", dependencies=None):
    module = ast.parse(code)
    compile(module, filename, "exec")
    declarations = {item.name: item for item in module.body if isinstance(item, (ast.ClassDef, ast.FunctionDef))}
    for name, fields in tree["structs"].items():
        cls = declarations.get(name)
        if not isinstance(cls, ast.ClassDef) or list(fields) != [
            part.target.id for part in cls.body if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name)
        ]:
            raise ValueError(f"Wrong structure {name}")
    for name, fn in tree["functions"].items():
        func = declarations.get(name)
        if not isinstance(func, ast.FunctionDef) or [a.arg for a in func.args.args] != list(fn["inputs"]):
            raise ValueError(f"Wrong function signature {name}")
    pure = {name: fn for name, fn in tree["functions"].items() if fn.get("pure")}
    variables = set(tree.get("variables", {}))
    for dep, spec in (dependencies or {}).items():
        variables.update(dep + "." + key for key in spec.get("variables", {}))
    symbols = symtable.symtable(code, filename, "exec")
    if pure:
        _check_purity(module, symbols, declarations, pure, filename, variables)
    for name, decl in tree.get("types", {}).items():
        cls = declarations.get(name)
        if not isinstance(cls, ast.ClassDef):
            raise ValueError(f"Missing type {name}")
        methods = {m.name: m for m in cls.body if isinstance(m, ast.FunctionDef)}
        readers = {}
        for method, signature in decl["methods"].items():
            func = methods.get(method)
            args = [a.arg for a in func.args.args] if func else []
            if not args or args[1:] != list(signature["inputs"]):
                raise ValueError(f"Wrong method signature {name}.{method}")
            if signature.get("pure"):
                readers[method] = {"inputs": args}
        if readers:
            _check_purity(module, symbols.lookup(name).get_namespace(), methods, readers, filename, variables)


@dataclass(frozen=True)
class _Dependency:
    tree: dict
    output: Path
    code: bytes
    lock_sha256: str
    target: str


def generate(args, tree, modules, rules, extras, target, options):
    if args.fixture:
        data = args.fixture.read_bytes()
        return data, {"provider": "offline fixture", "model": None, "sha256": digest(data)}
    instruction = INSTRUCTION
    if target not in SLUG:
        instruction = f"Implement one module in {target}. Preserve the declared API. Return raw source only."
    elif target != "Python":
        kind = "library" if tree.get("module") == "library" else "executable"
        if target == "C++" and kind == "library":
            kind = "header-only library"
        standard = "Rust " + options["edition"] if target == "Rust" else options["standard"]
        instruction = (f"Implement one {standard} {kind} using the standard library. "
                       "Return raw source. Preserve the API. Use native generics and optional values. "
                       "Use mod for sibling Rust modules and include sibling .hpp headers for C++.")
        for path in [rules, *extras]:
            if path and (path == rules or path.suffix in (".rs", ".cpp")):
                instruction += (f"\nMatch the interface used by this test client ({path.name}). "
                                "Do not include the client in the response.\n" + path.read_text(encoding="utf-8"))
    instruction += "\n" + PURITY_INSTRUCTION
    instruction += "\nOnly prompt declarations are public. Access only the declared API of direct dependencies."
    instruction += " Keep implementation helpers private. Honor the typed fields, defaults and read-only properties."
    instruction += "\nCompilation settings: " + json.dumps(options, ensure_ascii=False)
    if tree.get("exports"):
        instruction += "\nRe-export only the listed imported types. Their implementation files are in _stl/."
    if tree.get("types"):
        instruction += "\nProvide generic types with empty constructors (new in Rust) and the listed methods."
        instruction += " Pure methods also preserve the receiver."
        if target == "C++":
            instruction += " Use namespace promptc for C++ collections."
    if modules:
        instruction += "\nImport the local modules in uses by name. Their specifications follow.\n"
        instruction += json.dumps({name: mod.tree for name, mod in modules.items()}, ensure_ascii=False)
        instruction += "\nImplement only the following module."
    body = {"model": args.model, "stream": False, "options": {"temperature": 0},
            "prompt": instruction + "\n" + json.dumps(tree, ensure_ascii=False)}
    req = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=180) as response:
        result = json.load(response)
    return result["response"].encode(), {"provider": "local Ollama", "model": args.model,
            "reported_model": result.get("model"), "temperature": 0}


def example_count(tree):
    return sum(len(item["examples"]) for group in ("functions", "types")
               for item in tree.get(group, {}).values())


def support_files(src, target, tree):
    """Return the test adapter, its auxiliary sources and the runtime assets."""
    ext = {"Python": ".py", "Rust": ".rs", "C++": ".cpp"}[target]
    suite = src.with_name(src.stem + "_test" + ext)
    rules = next((p for p in (src.with_suffix(".rules.py"), src.with_name("rules.py"))
                  if p.is_file() and p != src.with_suffix(".py")), None)
    if target == "Python":
        return rules, [suite] if suite.is_file() else [], []
    adapter = src.with_suffix(".native.py")
    if tree.get("types") and not adapter.exists():
        adapter = src.with_name("collections.native.py")
    assets = [p for p in (src.with_suffix(".template.html"), src.with_name(src.stem + "_ui.py"))
              if p.is_file()]
    # Native adapters may share a reference model with the Python suite.
    extras = [p for p in (suite, rules) if p and p.is_file()]
    return adapter if adapter.exists() else None, extras, assets


def compile_native(source, dest, standard, *, tests=False):
    """Compile an executable, test harness, Rust library or C++ header."""
    binary = dest / (source.stem + (".exe" if os.name == "nt" else ""))
    if source.suffix == ".rs":
        cmd = [os.getenv("RUSTC", "rustc"), standard, "--crate-name", "prompt_" + source.stem]
        if tests and "#[test]" in source.read_text(encoding="utf-8"):
            cmd.append("--test")
        cmd.extend([str(source), "-o", str(binary)])
    else:
        cmd = [os.getenv("CXX", "g++"), standard]
        if source.suffix == ".hpp":
            # Include the header from a real translation unit.
            wrapper = dest / "_header.cpp"
            wrapper.write_text(f'#include "{source.name}"\n', encoding="utf-8")
            cmd.extend(["-fsyntax-only", str(wrapper)])
            binary = source
        else:
            cmd.extend([str(source), "-o", str(binary)])
    subprocess.run(cmd, check=True, timeout=120)
    return binary


def compile_module(tree, source, standard):
    if tree.get("module") == "library" and source.suffix == ".rs":
        dest = source.with_name(f"lib{source.stem}.rlib")
        subprocess.run([os.getenv("RUSTC", "rustc"), standard, "--crate-type=lib",
                        str(source), "-o", str(dest)], check=True, timeout=120)
        return dest
    return compile_native(source, source.parent, standard)


def stage(folder, output, code, modules, assets):
    candidate = folder / output.name
    candidate.write_bytes(code)
    for mod in modules.values():
        path = folder / mod.output
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mod.code)
    for item in assets:
        shutil.copyfile(item, folder / item.name)
    return candidate


def standard_flag(target, options):
    if target == "Rust":
        return "--edition=" + options["edition"]
    if target == "C++":
        return "-std=" + options["standard"]
    return ""


def run_tests(tree, candidate, rules, extras, target, standard):
    data = json.dumps(tree).encode("utf-8")
    python = [sys.executable, "-I", "-B"]
    if target == "Python":
        if example_count(tree):
            subprocess.run([*python, str(Path(__file__).resolve()), "_examples", str(candidate)],
                           input=data, check=True, timeout=30)
        if rules:
            subprocess.run([*python, str(rules), str(candidate)], input=data, check=True, timeout=60)
        elif not example_count(tree):
            print("No executable examples or external tests. Checked interface only.")
        return

    binary = compile_module(tree, candidate, standard)
    suite = next((p for p in extras if p.suffix in (".rs", ".cpp")), None)
    if suite:
        staged_suite = candidate.parent / suite.name
        shutil.copyfile(suite, staged_suite)
        binary = compile_native(staged_suite, candidate.parent, standard, tests=True)
    if rules:
        subprocess.run([*python, str(rules), str(binary), target], input=data, check=True, timeout=120,
                       env={**os.environ, "PROMPTC_STANDARD": standard})
    elif example_count(tree):
        raise ValueError("Native examples require a <name>.native.py adapter")
    elif suite:
        subprocess.run([str(binary)], check=True, timeout=60)
    else:
        print("Compiled successfully. No executable examples or native tests.")


def accept(staged, output, lock, record):
    next_lock = staged.parent / lock.name
    next_lock.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    previous = output.read_bytes() if output.exists() else None
    staged.replace(output)
    try:
        next_lock.replace(lock)
    except OSError:
        if previous is None:
            output.unlink()
        else:
            output.write_bytes(previous)
        raise
    print("Accepted", output)


def run():
    if sys.argv[1:2] == ["_examples"]:
        _run_examples(json.load(sys.stdin.buffer), Path(sys.argv[2]))
        return

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["ast", "check", "type", "build", "verify", "test", "regenerate", "accept-authored"])
    cli.add_argument("source", nargs="?", help="prompt path, or a type expression for type")
    cli.add_argument("--function", help="print a single function with ast")
    selection = cli.add_mutually_exclusive_group()
    selection.add_argument("--target", type=str.lower, help="python, rust, cpp or all. Defaults to the project setting")
    selection.add_argument("--profile", help="named mixed-language profile from promptc.toml")
    providers = cli.add_mutually_exclusive_group()
    providers.add_argument("--fixture", type=Path, help="replay a saved target-language response")
    providers.add_argument("--model", help="installed model name for local Ollama")
    args = cli.parse_args()
    if args.profile and args.action not in ("verify", "build", "test", "accept-authored"):
        cli.error("Use --profile with verify, build, test or accept-authored. Regenerate each source by target.")
    if args.function and args.action != "ast":
        cli.error("--function is available for ast")
    experimental = args.target and args.target not in (*TARGETS, "all")
    if experimental:
        if args.action not in ("build", "regenerate") or not (args.model or args.fixture):
            cli.error("Unregistered targets require build or regenerate with --model or --fixture for a draft")
        if not re.fullmatch("[a-z][a-z0-9_-]*", args.target):
            cli.error("Invalid target name")
    if not experimental and (args.model or args.fixture) and args.action != "regenerate":
        cli.error("--model and --fixture are available for regenerate")
    if args.action == "type":
        if not args.source:
            cli.error("Specify a type, e.g. 'Queue[text]'")
        ref = parse_type(args.source)
        for target in ([TARGETS[args.target]] if args.target in TARGETS else SPELLINGS):
            print(target, spell_type(ref, target))
        return
    src = Path(args.source) if args.source else None
    if src is None:
        prompts = list(Path(".").glob("*.prompt"))
        if len(prompts) != 1:
            cli.error("Specify a .prompt file when the directory has zero or multiple prompts")
        src = prompts[0]
    if src.suffix != ".prompt":
        cli.error("Expected a .prompt file")
    src = src.resolve()
    project = Project.find(src)
    if args.action == "ast":
        text = src.read_text(encoding="utf-8")
        tree = parse(text)
        if args.target:
            project.selection(args.target, legacy_targets(text))
        if args.function:
            if args.function not in tree["functions"]:
                cli.error(f"Unknown function {args.function}")
            tree = {args.function: tree["functions"][args.function]}
        print(json.dumps(tree, indent=2))
        return
    if args.action == "regenerate" and not (args.model or args.fixture):
        cli.error("Choose --model or --fixture")
    if args.target == "all" and args.fixture:
        cli.error("Replay a fixture for a single target")
    root = load_module(src)
    if experimental:
        settings = (project.config or {}).get("targets", {}).get(args.target, {})
        draft, _ = generate(args, root.tree, root.deps, None, [], args.target, settings)
        path = project.root / "build" / "drafts" / args.target / f"{src.stem}.{args.target}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(draft)
        print("Unverified source draft only. No compiler, tests or lock for this backend.", path)
        return
    if args.action == "check":
        print("Checked", src.name, "public names:", ", ".join(sorted(public_names(root.tree))))
        return
    bindings = project.profile(args.profile, root.tree)
    targets = ["Python"] if bindings else project.selection(args.target, root.legacy)
    for target in targets:
        build(root, args.action, target, {}, args, bindings)


@dataclass
class Module:
    path: Path
    source: bytes
    tree: dict
    api: dict
    deps: dict
    project: Project
    legacy: list


def load_module(src, cache=None, parents=()):
    """Resolve the public contracts independently of any runtime or snapshot."""
    if cache is None:
        cache = {}
    if src.stem in parents:
        raise ValueError("Module cycle: " + " -> ".join((*parents, src.stem)))
    if src.stem in cache:
        if cache[src.stem].path != src:
            raise ValueError(f"Ambiguous module {src.stem}")
        return cache[src.stem]
    project = Project.find(src)
    source = src.read_bytes()
    text = source.decode("utf-8")
    tree, legacy = parse(text), legacy_targets(text)
    deps = {name: load_module(project.dependency(src, name), cache, (*parents, src.stem))
            for name in tree.get("uses", [])}
    imports = {name: mod.api for name, mod in deps.items()}
    if not legacy:
        for name in public_names(tree):
            if name.startswith("_"):
                raise ValueError(f"Public declarations cannot start with an underscore: {name}")
        validate(tree, imports, parse_type)
    mod = Module(src, source, tree, interface(tree, imports), deps, project, legacy)
    cache[src.stem] = mod
    return mod


def compiler_hash(target, mixed):
    parts = ["promptc.py", "promptc_project.py", "promptc_types.py", "promptc_api.py"]
    if target != "Python":
        parts.append("promptc_native_api.py")
    if mixed:
        parts.append("promptc_bindings.py")
    return digest(b"\0".join(Path(__file__).with_name(name).read_bytes() for name in parts))


def build(mod, action, target, modules, args=None, bindings=None):
    """Verify each selected dependency before testing or publishing a candidate."""
    src, tree, project = mod.path, mod.tree, mod.project
    profile = args.profile if args else None
    bindings = bindings or {}
    if mod.legacy and project.config is None:
        project.selection(target, mod.legacy)
    options = project.options(target, tree)
    standard = standard_flag(target, options)
    if target == "Python" and action != "verify":
        check_python(options)
    direct = {}
    for name, dep in mod.deps.items():
        dep_target = "C++" if name in bindings else target
        if name in modules and modules[name].target != dep_target:
            raise ValueError(f"Conflicting language choices for {name}")
        if name not in modules:
            modules[name] = build(dep, "verify", dep_target, modules)
        direct[name] = modules[name]
    output, lock, relative = project.paths(src, tree, target, profile)
    rules, extras, assets = support_files(src, target, tree)
    if action == "regenerate":
        code, provider = generate(args, tree, direct, rules, extras, target, options)
    else:
        code = output.read_bytes()
        if action in ("test", "accept-authored"):
            provider = {"provider": "Codex-authored snapshot", "model": None}
        else:
            lock_bytes = lock.read_bytes()
            saved = json.loads(lock_bytes)
            provider = saved["generation"]

    record = {
        "format": 3, "target": target, "source": src.name, "output": output.name,
        "source_sha256": digest(mod.source), "output_sha256": digest(code),
        "compiler_sha256": compiler_hash(target, bool(bindings)), "settings": options,
        "contract_tests_sha256": digest(rules.read_bytes()) if rules else None,
        "example_count": example_count(tree), "generation": provider,
    }
    if extras or assets:
        record["support_sha256"] = {p.name: digest(p.read_bytes()) for p in extras + assets}
    if direct:
        record["dependency_locks_sha256"] = {name: d.lock_sha256 for name, d in direct.items()}
    glue = {}
    if bindings:
        import promptc_bindings as bridge
        record["profile"] = profile
        record["bindings"] = {}
        for name, settings in bindings.items():
            wrapper = lock.parent / f"{name}.bind.cpp"
            data = bridge.render(name, direct[name].tree)
            if action in ("verify", "build") and wrapper.read_bytes() != data:
                raise ValueError(f"Stale binding for {name}")
            glue[name] = (wrapper, data)
            version = saved["bindings"][name]["version"] if action == "verify" else bridge.version()
            record["bindings"][name] = {**settings, "version": version, "wrapper_sha256": digest(data)}
    if action in ("build", "verify") and record != saved:
        raise ValueError(f"Stale snapshot for {src.name} ({target})")

    imports = {name: d.tree for name, d in direct.items()}
    if target == "Python":
        check(code, tree, output.name, imports)
        if not mod.legacy:
            check_python_api(ast.parse(code), tree, imports, output.name)
    elif not mod.legacy:
        from promptc_native_api import check_native
        check_native(code, tree, imports, target, output.name)
    if args is None:
        if target == "Python" and not mod.legacy:
            code = python_public_module(code, tree)
        return _Dependency(mod.api, relative, code, digest(lock_bytes), target)
    if action in ("verify", "build"):
        print("Verified", lock)
        if action == "verify":
            return

    lock.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=lock.parent) as tmp:
        folder = Path(tmp).resolve()
        if action == "build":
            folder = project.root / "build" / (profile or SLUG[target]) / relative.parent
            folder.mkdir(parents=True, exist_ok=True)
        staged_code = code
        if action == "build" and target == "Python" and not mod.legacy and tree.get("module") == "library":
            staged_code = python_public_module(code, tree)
        candidate = stage(folder, output, staged_code, modules, assets)
        for name, (wrapper, data) in glue.items():
            staged = folder / wrapper.name
            staged.write_bytes(data)
            opts = mod.deps[name].project.options("C++", direct[name].tree)
            extension = bridge.compile_extension(staged, name, opts["standard"])
            if action != "build":
                run_tests(direct[name].tree, extension, None, [], "Python", "")
        if action == "build":
            print("Built", candidate if target == "Python" else compile_module(tree, candidate, standard))
            return
        run_tests(tree, candidate, rules, extras, target, standard)
        if candidate.read_bytes() != code:
            raise ValueError("The staged source changed during testing")
        if action == "test":
            return
        if bindings:
            # One host implementation serves both profiles. Commit only the adapters and profile lock.
            for wrapper, data in glue.values():
                staged = folder / wrapper.name
                staged.write_bytes(data)
                staged.replace(wrapper)
            next_lock = folder / lock.name
            next_lock.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
            next_lock.replace(lock)
            print("Accepted", lock)
        else:
            accept(candidate, output, lock, record)


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
