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

INSTRUCTION = """Implement the AST as one Python 3.10 standard-library module.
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


TARGETS = {"python": "Python", "rust": "Rust", "cpp": "C++", "c++": "C++"}
# Portable names are independent of the implementation's storage choices.
CONTAINERS = {"Queue": 1, "Stack": 1, "LinkedList": 1, "Deque": 1, "BinarySearchTree": 2}
ARITY = {**CONTAINERS, "List": 1, "Optional": 1, "Pair": 2, "text": 0, "integer": 0, "boolean": 0}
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
    name = ref["name"].removeprefix("stl.")
    args = [spell_type(item, target) for item in ref["arguments"]]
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
    if not lines or not lines[0][1].startswith("Language: "):
        raise ValueError("Expected Language: Python, Rust or C++")
    targets = [s.strip() for s in lines[0][1].split(":", 1)[1].split(",")]
    if len(set(targets)) != len(targets) or any(t not in SPELLINGS for t in targets):
        raise ValueError("List each language once, choosing Python, Rust or C++")
    tree = {"language": targets[0], "structs": {}, "functions": {}}
    if len(targets) > 1:
        tree["targets"] = targets
    pos = 1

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

    def fields(indent, *, data=False, paths=False):
        nonlocal pos
        values = {}
        key = IDENT + (rf"(?:\.{IDENT})*" if paths else "")
        while peek() and peek().startswith(" " * indent):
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
            values[name] = value
            pos += 1
        return values

    if peek() == "Module: library":
        tree["module"] = "library"
        pos += 1

    if (peek() or "").startswith("Uses:"):
        names = [name.strip() for name in peek()[5:].split(",")]
        if any(not re.fullmatch(IDENT, name) or keyword.iskeyword(name) for name in names):
            raise error("Expected a comma-separated list of sibling module names")
        if len(names) != len(set(names)):
            raise error("Duplicate module in Uses")
        tree["uses"] = names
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

    def annotation(value):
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

    while peek():
        head = re.fullmatch(rf"(Type|Struct|Function|Pure Function) ({IDENT})(?:\[([^]]+)\])?:", peek())
        if not head:
            raise error("Expected a Type, Struct, Function or Pure Function declaration")
        kind, name, params = head.groups()
        params = [p.strip() for p in params.split(",")] if params else []
        if len(set(params)) != len(params) or any(not re.fullmatch(IDENT, p) for p in params):
            raise error("Expected distinct type parameters")
        if any(name in tree.get(group, {}) for group in ("types", "structs", "functions")):
            raise error(f"Duplicate declaration {name}")
        pos += 1
        if kind == "Type":
            item = {"parameters": params, "behavior": behavior(name), "methods": methods(),
                    "examples": examples(name)}
            for case in item["examples"]:
                ref = parse_type(case["given"].get("type", name))
                if ref["name"] != name or len(ref["arguments"]) != len(params):
                    raise error(f"Expected a concrete {name} in the example")
            tree.setdefault("types", {})[name] = item
            continue
        if kind == "Struct":
            tree["structs"][name] = {k: annotation(v) for k, v in fields(2).items()}
            if params:
                tree.setdefault("struct_parameters", {})[name] = params
            continue
        take("  Inputs:")
        inputs = {k: annotation(v) for k, v in fields(4).items()}
        if not peek() or not peek().startswith("  Returns: "):
            raise error(f"Missing Returns in {name}")
        returns = annotation(peek().split(": ", 1)[1].strip())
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


def _arguments(module, structs, inputs, given):
    scripted = []

    def make(kind, value):
        if kind in structs:
            record = {field: make(structs[kind][field], v) for field, v in value.items()}
            return getattr(module, kind)(**record)
        if kind == "random generator":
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
        if kind in structs and key not in given:
            given = {key: given}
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
    spec = importlib.util.spec_from_file_location("_promptc_candidate", candidate)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    count = 0
    for name, fn in tree["functions"].items():
        for i, case in enumerate(fn["examples"], 1):
            try:
                args, scripts = _arguments(module, tree["structs"], fn["inputs"], case["given"])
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


def _check_purity(module, symbols, declarations, pure, filename):
    """Diagnose obvious effects in marked Python functions and their direct local calls."""
    scopes = {scope.get_name(): scope for scope in symbols.get_children()}
    imports = dict(_imports(module.body))
    mutable = set(_mutable_literals(module.body))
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


def check(code, tree, filename="<generated>"):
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
    symbols = symtable.symtable(code, filename, "exec")
    if pure:
        _check_purity(module, symbols, declarations, pure, filename)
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
            _check_purity(module, symbols.lookup(name).get_namespace(), methods, readers, filename)


@dataclass(frozen=True)
class _Dependency:
    tree: dict
    output: str
    code: bytes
    lock_sha256: str


def generate(args, tree, modules, rules, extras):
    if args.fixture:
        data = args.fixture.read_bytes()
        return data, {"provider": "offline fixture", "model": None, "sha256": digest(data)}
    target = tree["language"]
    instruction = INSTRUCTION
    if target != "Python":
        kind = "library" if tree.get("module") == "library" else "executable"
        if target == "C++" and kind == "library":
            kind = "header-only library"
        standard = "Rust 2021" if target == "Rust" else "C++17"
        instruction = (f"Implement one {standard} {kind} using the standard library. "
                       "Return raw source. Preserve the API. Use native generics and optional values. "
                       "Use mod for sibling Rust modules and include sibling .hpp headers for C++.")
        for path in [rules, *extras]:
            if path and (path == rules or path.suffix in (".rs", ".cpp")):
                instruction += (f"\nMatch the interface used by this test client ({path.name}). "
                                "Do not include the client in the response.\n" + path.read_text(encoding="utf-8"))
    instruction += "\n" + PURITY_INSTRUCTION
    if tree.get("types"):
        instruction += "\nProvide generic types with empty constructors (new in Rust) and the listed methods."
        instruction += " Pure methods also preserve the receiver. Use namespace promptc for C++ collections."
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


def target_tree(source, target):
    tree = parse(source.decode("utf-8"))
    if target not in tree.get("targets", [tree["language"]]):
        raise ValueError(f"Target {target} is not declared in Language")
    tree["language"] = target
    return tree


def output_path(src, tree):
    suffix = {"Python": ".py", "Rust": ".rs",
              "C++": ".hpp" if tree.get("module") == "library" else ".cpp"}
    return src.with_suffix(suffix[tree["language"]])


def support_files(src, target):
    """Return the test adapter, its auxiliary sources and the runtime assets."""
    ext = {"Python": ".py", "Rust": ".rs", "C++": ".cpp"}[target]
    suite = src.with_name(src.stem + "_test" + ext)
    rules = next((p for p in (src.with_suffix(".rules.py"), src.with_name("rules.py"))
                  if p.is_file() and p != src.with_suffix(".py")), None)
    if target == "Python":
        return rules, [suite] if suite.is_file() else [], []
    adapter = src.with_suffix(".native.py")
    assets = [p for p in (src.with_suffix(".template.html"), src.with_name(src.stem + "_ui.py"))
              if p.is_file()]
    # Native adapters may share a reference model with the Python suite.
    extras = [p for p in (suite, rules) if p and p.is_file()]
    return adapter if adapter.exists() else None, extras, assets


def compile_native(source, dest, *, tests=False):
    """Compile an executable, test harness, Rust library or C++ header."""
    binary = dest / (source.stem + (".exe" if os.name == "nt" else ""))
    if source.suffix == ".rs":
        cmd = [os.getenv("RUSTC", "rustc"), "--edition=2021", "--crate-name", "prompt_" + source.stem]
        if tests and "#[test]" in source.read_text(encoding="utf-8"):
            cmd.append("--test")
        cmd.extend([str(source), "-o", str(binary)])
    else:
        cmd = [os.getenv("CXX", "g++"), "-std=c++17"]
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


def compile_module(tree, source):
    if tree.get("module") == "library" and source.suffix == ".rs":
        dest = source.with_name(f"lib{source.stem}.rlib")
        subprocess.run([os.getenv("RUSTC", "rustc"), "--edition=2021", "--crate-type=lib",
                        str(source), "-o", str(dest)], check=True, timeout=120)
        return dest
    return compile_native(source, source.parent)


def stage(folder, output, code, modules, assets):
    candidate = folder / output.name
    candidate.write_bytes(code)
    for mod in modules.values():
        (folder / mod.output).write_bytes(mod.code)
    for item in assets:
        shutil.copyfile(item, folder / item.name)
    return candidate


def run_tests(tree, candidate, rules, extras):
    data = json.dumps(tree).encode("utf-8")
    target = tree["language"]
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

    binary = compile_module(tree, candidate)
    suite = next((p for p in extras if p.suffix in (".rs", ".cpp")), None)
    if suite:
        staged_suite = candidate.parent / suite.name
        shutil.copyfile(suite, staged_suite)
        binary = compile_native(staged_suite, candidate.parent, tests=True)
    if rules:
        subprocess.run([*python, str(rules), str(binary), target], input=data, check=True, timeout=120)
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
    cli.add_argument("action", choices=["ast", "type", "build", "verify", "test", "regenerate", "accept-authored"])
    cli.add_argument("source", nargs="?", help="prompt path, or a type expression for type")
    cli.add_argument("--function", help="print a single function with ast")
    cli.add_argument("--target", type=str.lower, choices=[*TARGETS, "all"], help="default: first declared target")
    providers = cli.add_mutually_exclusive_group()
    providers.add_argument("--fixture", type=Path, help="replay a saved target-language response")
    providers.add_argument("--model", help="installed model name for local Ollama")
    args = cli.parse_args()
    if args.function and args.action != "ast":
        cli.error("--function is available for ast")
    if (args.model or args.fixture) and args.action != "regenerate":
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
    source = src.read_bytes()
    tree = parse(source.decode("utf-8"))
    if args.action == "ast":
        if args.target in TARGETS:
            tree = target_tree(source, TARGETS[args.target])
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
    targets = (tree.get("targets", [tree["language"]]) if args.target == "all"
               else [TARGETS.get(args.target, tree["language"])])
    for target in targets:
        build(src, args, target, {})


def build(src, args, target, modules, parents=()):
    """Verify the selected target's dependencies once, from the leaves up."""
    action = "verify" if parents else args.action
    source = src.read_bytes()
    tree = target_tree(source, target)
    chain = parents + (src.stem,)
    for name in tree.get("uses", []):
        if name in chain:
            raise ValueError("Module cycle: " + " -> ".join(chain + (name,)))
        if name not in modules:
            dep = src.with_name(f"{name}.prompt")
            if name == "stl" and not dep.is_file():
                dep = Path(__file__).resolve().parent / "stl" / "stl.prompt"
            modules[name] = build(dep, args, target, modules, chain)

    output = output_path(src, tree)
    lock = src.with_suffix(".lock.json" if target == "Python" else output.suffix + ".lock.json")
    rules, extras, assets = support_files(src, target)
    if action == "regenerate":
        code, provider = generate(args, tree, modules, rules, extras)
    else:
        code = output.read_bytes()
        if action in ("test", "accept-authored"):
            provider = {"provider": "Codex-authored snapshot", "model": None}
        else:
            lock_bytes = lock.read_bytes()
            saved = json.loads(lock_bytes)
            provider = saved["generation"]

    record = {
        "format": 2, "target": target, "source": src.name, "output": output.name,
        "source_sha256": digest(source), "output_sha256": digest(code),
        "compiler_sha256": digest(Path(__file__).read_bytes()),
        "contract_tests_sha256": digest(rules.read_bytes()) if rules else None,
        "example_count": example_count(tree), "generation": provider,
    }
    if extras or assets:
        record["support_sha256"] = {p.name: digest(p.read_bytes()) for p in extras + assets}
    if tree.get("uses"):
        record["dependency_locks_sha256"] = {name: modules[name].lock_sha256 for name in tree["uses"]}
    if action in ("build", "verify") and record != saved:
        raise ValueError(f"Stale snapshot for {src.name} ({target})")
    if target == "Python":
        check(code, tree, output.name)
    if parents:
        return _Dependency(tree, output.name, code, digest(lock_bytes))
    if action in ("build", "verify"):
        print("Verified", output)
        if action == "build":
            folder = {"Python": "python", "Rust": "rust", "C++": "cpp"}[target]
            dest = src.parent.resolve() / "build" / folder
            dest.mkdir(parents=True, exist_ok=True)
            candidate = stage(dest, output, code, modules, assets)
            print("Built", candidate if target == "Python" else compile_module(tree, candidate))
        return
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        candidate = stage(Path(folder).resolve(), output, code, modules, assets)
        run_tests(tree, candidate, rules, extras)
        if candidate.read_bytes() != code:
            raise ValueError("The staged source changed during testing")
        if action != "test":
            accept(candidate, output, lock, record)


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
