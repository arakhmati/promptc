"""Parse .prompt specifications, run their examples, and pin target-specific snapshots."""

import argparse
import ast
from collections import deque
from dataclasses import asdict, dataclass
from copy import copy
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
import promptc_targets as targets
from promptc_project import Project, SLUG, PORTABLE, PRIVATE_ONLY, OBJECTS, legacy_targets, check_python, workspace_languages
from promptc_api import check_python_api, interface, public_names, python_public_module
from promptc_types import BUILTIN_ARITY, validate
from promptc_language import import_line, imports_for, surface, strategy, parse_strategy

VERSION = "0.2.0"
APPLICATION_ACTIONS = ("formulas", "scenarios", "performance", "drift", "pack", "reconstruct", "audit")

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

STAGING_PREFIX = "tmp-promptc-"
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
    args = []
    for index, item in enumerate(split_types(inner) if inner is not None else ()):
        if name in ("Tensor", "Array") and index:
            if not re.fullmatch(rf"[1-9][0-9]*|{IDENT}", item):
                raise ValueError(f"{name} expects a positive integer or symbolic dimension, got {item!r}")
            args.append({"name": item, "arguments": []})
        else:
            args.append(parse_type(item))
    if name == "Tensor" and len(args) < 2:
        raise ValueError("Tensor expects a numeric element type and at least one dimension")
    short = name.removeprefix("stl.")
    if short in ARITY and len(args) != ARITY[short]:
        raise ValueError(f"{name} expects {ARITY[short]} type argument(s)")
    return {"name": name, "arguments": args}


def spell_type(ref, target):
    if target not in SPELLINGS:
        return targets.spell_type(ref, target)
    from promptc_types import FIXED_SCALARS

    names = dict(zip(("integer", "text", "boolean", "List", "Pair", "Optional", "none"), SPELLINGS[target]))
    names.update(dict(zip(("real", "Tuple", "Map", "Iterator", "any", "TypeOf"), {
        "Python": ("float", "tuple", "dict", "Iterator", "Any", "type"),
        "Rust": ("f64", "Vec", "std::collections::BTreeMap", "Iterator", "dyn Any", "TypeId"),
        "C++": ("double", "std::vector", "std::map", "iterator", "std::any", "std::type_index"),
    }[target])))
    names["Path"] = {"Python": "str", "Rust": "std::path::PathBuf", "C++": "std::filesystem::path"}[target]
    name = ref["name"].removeprefix("stl.")
    args = [spell_type(item, target) for item in ref["arguments"]]
    if name in FIXED_SCALARS[target]:
        return FIXED_SCALARS[target][name]
    if name == "Tensor":
        result = args[0]
        for _ in args[1:]:
            result = f"list[{result}]" if target == "Python" else f"{names['List']}<{result}>"
        return result
    if name == "Array":
        return {"Python": f"list[{args[0]}]", "Rust": f"[{args[0]}; {args[1]}]",
                "C++": f"std::array<{args[0]}, {args[1]}>"}[target]
    if name in ("View", "MutableView", "Reference") and len(args) == 1:
        item = args[0]
        return {
            "View": {"Python": f"Sequence[{item}]", "Rust": f"&[{item}]", "C++": f"std::span<const {item}>"},
            "MutableView": {"Python": f"MutableSequence[{item}]", "Rust": f"&mut [{item}]", "C++": f"std::span<{item}>"},
            "Reference": {"Python": item, "Rust": f"&{item}", "C++": f"const {item}&"},
        }[name][target]
    if name == "Result" and len(args) == 2:
        if target == "Python":
            return f"dict[str, {args[0]} | {args[1]}]"
        names["Result"] = "std::variant" if target == "C++" else "Result"
    names["Buffer"] = names["List"]
    names["Set"] = {"Python": "set", "Rust": "std::collections::BTreeSet", "C++": "std::set"}[target]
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
    from promptc_effects import set_modes, split_mode
    lines = [(i, line.rstrip()) for i, line in enumerate(source.splitlines(), 1)
             if line.strip()]
    if not lines:
        raise ValueError("Empty prompt")
    pos = 1 if legacy_targets(source) else 0
    if lines[0][1].startswith("Implementation:"):
        return parse_strategy(source)
    if lines[0][1].startswith("Contract:"):
        from promptc_contracts import parse_contract
        return parse_contract(lines)
    if lines[0][1].startswith(("Tests:", "Benchmark:")):
        from promptc_trials import parse_suite
        return parse_suite(source)
    if lines[0][1].startswith("Binding "):
        from promptc_bindings import parse_binding
        return parse_binding(source)
    tree = {"classes": {}, "variants": {}, "functions": {}}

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

    def fields(indent, *, data=False, paths=False, owner=None, ownership=None):
        nonlocal pos
        values = {}
        key = IDENT + (rf"(?:\.{IDENT})*" if paths else "")
        while peek() and peek().startswith(" " * indent):
            if owner and peek().startswith(" " * indent + "Property "):
                break
            mode, line = None, peek()[indent:]
            if ownership is not None:
                mode, line = split_mode(line)
            match = re.fullmatch(rf"({key}): +(.+)", line)
            if not match:
                raise error("Expected an indented name and value")
            name, value = match.groups()
            if mode:
                ownership[name] = mode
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

    if (peek() or "").startswith("Package: "):
        package = peek().split(": ", 1)[1]
        if not all(segment.isidentifier() for segment in package.split(".")):
            raise error("Invalid package name")
        tree["package"] = package
        pos += 1
    if peek() == "Uses:":
        pos += 1
        tree["uses"], tree["imports"] = [], {}
        while (peek() or "").startswith("  "):
            name, rule = import_line(peek()[2:])
            if name in tree["imports"]:
                raise error(f"Duplicate import {name}")
            tree["uses"].append(name)
            tree["imports"][name] = rule
            pos += 1
        if not tree["uses"]:
            raise error("Expected indented imports")
    while peek() and peek().partition(":")[0] in ("Uses", "Requires", "Exports"):
        header, _, content = peek().partition(":")
        names = [item.strip() for item in content.split(",")]
        if any(not re.fullmatch(IDENT, n) or keyword.iskeyword(n) for n in names):
            raise error(f"Expected names in {header}")
        if len(names) != len(set(names)) or header.lower() in tree:
            raise error(f"Duplicate {header}")
        tree[header.lower()] = names
        pos += 1

    def behavior(name, section="Behavior"):
        nonlocal pos
        take(f"  {section}:")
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

    companion = re.fullmatch(r"(Script|Test|Header|Asset|Source|Section): (.+)", lines[0][1])
    if companion:
        role, path = companion.groups()
        if role == "Section" and not re.fullmatch(IDENT, path):
            raise error("Expected a simple section name")
        if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", path) or ".." in path.split("/"):
            raise error("Expected a workspace-relative source path")
        pos = 1
        item = {"kind": role.lower(), "name" if role == "Section" else "source": path}
        while (peek() or "").startswith("  Import: "):
            from promptc_contracts import import_path
            item.setdefault("imports", []).append(import_path(peek()[10:]))
            pos += 1
        item.update(behavior=behavior(path), examples=examples(path))
        if peek() or not item["examples"]:
            raise error("Expected Behavior followed by Examples")
        return item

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
            inputs, ownership = {}, {}
            for param in split_types(parameters) if parameters else ():
                mode, param = split_mode(param)
                key, _, value = param.partition(":")
                if not re.fullmatch(IDENT, key) or key in inputs or not value.strip():
                    raise error(f"Invalid method parameter {param}")
                inputs[key] = annotation(value.strip())
                if mode:
                    ownership[key] = mode
            result[method] = {"inputs": inputs, "returns": annotation(returns)}
            if pure:
                result[method]["pure"] = True
            set_modes(result[method], ownership, error)
            pos += 1
        return result

    def declare(name, visibility):
        if name in tree.get("visibility", {}):
            raise error(f"Duplicate declaration {name}")
        tree.setdefault("visibility", {})[name] = visibility.lower()

    while peek():
        visibility, _, declaration = peek().partition(" ")
        if visibility == "Struct" or declaration.startswith("Struct "):
            raise error("Use Class with an indented Fields section instead of Struct")
        scopes = ("Public", "Internal", "Private")
        if visibility not in scopes or declaration.partition(" ")[0] in scopes:
            raise error("Begin each declaration with exactly one of Public, Internal or Private")
        if visibility == "Internal" and not tree.get("package"):
            raise error("Internal declarations require a package")
        val = re.fullmatch(rf"(Variable|Constant) ({IDENT}): (.+)", declaration)
        if val:
            kind, name, raw = val.groups()
            declare(name, visibility)
            typ, sep, init = raw.partition(" = ")
            item = {"type": annotation(typ)}
            if sep:
                item["value"] = json.loads(init)
            elif kind == "Constant":
                raise error(f"Missing constant value for {name}")
            tree.setdefault(kind.lower() + "s", {})[name] = item
            pos += 1
            continue
        head = re.fullmatch(rf"(Class|Trait|Variant|Function|Pure Function) ({IDENT})(?:\[([^]]+)\])?:", declaration)
        if not head:
            raise error("Expected a Class, Trait, Variant, Function, Pure Function, Constant or Variable declaration")
        kind, name, params = head.groups()
        params = [p.strip() for p in params.split(",")] if params else []
        if len(set(params)) != len(params) or any(not re.fullmatch(IDENT, p) for p in params):
            raise error("Expected distinct type parameters")
        declare(name, visibility)
        pos += 1
        if kind == "Variant":
            cases = fields(2)
            if not cases:
                raise error(f"Expected at least one case in {name}")
            tree["variants"][name] = {"parameters": params, "cases": {
                tag: annotation(value, name, tag) for tag, value in cases.items()
            }}
            continue
        if kind == "Trait":
            trait = {"parameters": params}
            if peek() == "  Behavior:":
                trait["behavior"] = behavior(name)
            trait["methods"] = methods()
            if not trait["methods"]:
                raise error(f"Expected at least one method in trait {name}")
            tree.setdefault("traits", {})[name] = trait
            continue
        if kind == "Class":
            traits = []
            if (peek() or "").startswith("  Implements: "):
                traits = list(split_types(peek().split(": ", 1)[1]))
                if len(traits) != len(set(traits)):
                    raise error(f"Duplicate trait in {name}")
                for trait in traits:
                    annotation(trait)
                pos += 1
            public_fields, properties = {}, {}
            if peek() == "  Fields:":
                pos += 1
                public_fields = fields(4, owner=name)
                while (peek() or "").startswith("    Property "):
                    prop, _, kind_text = peek().removeprefix("    Property ").partition(": ")
                    if (not re.fullmatch(IDENT, prop) or not kind_text or prop in properties
                            or prop in public_fields):
                        raise error(f"Invalid or duplicate property in {name}")
                    properties[prop] = annotation(kind_text, name, prop)
                    pos += 1
            item = {"parameters": params, "fields": public_fields, "properties": properties,
                    "behavior": behavior(name) if peek() == "  Behavior:" else "",
                    "methods": methods() if peek() == "  Methods:" else {},
                    "examples": examples(name)}
            if traits:
                item["implements"] = traits
            overlap = (public_fields.keys() | properties.keys()) & item["methods"].keys()
            if overlap:
                raise error(f"Duplicate class member {name}.{sorted(overlap)[0]}")
            for case in item["examples"]:
                ref = parse_type(case["given"].get("type", name))
                if ref["name"] != name or len(ref["arguments"]) != len(params):
                    raise error(f"Expected a concrete {name} in the example")
            tree["classes"][name] = item
            continue
        take("  Inputs:")
        ownership = {}
        fn = {"inputs": fields(4, owner=name, ownership=ownership)}
        while (peek() or "").startswith(("  Returns: ", "  Modifies:", "  Effects:")):
            header, _, value = peek().strip().partition(":")
            key = header.lower()
            if key in fn:
                raise error(f"Duplicate {header} in {name}")
            if header == "Returns":
                fn[key] = annotation(value.strip(), name, "returns")
                pos += 1
                continue
            if kind == "Pure Function":
                raise error(f"Pure Function {name} cannot declare {header}")
            if value:
                items = [v.strip() for v in value.split(",")]
                pos += 1
            else:
                items = [v.strip() for v in behavior(name, header).splitlines() if v.strip()]
            if not all(items) or len(set(items)) != len(items):
                raise error(f"Expected distinct {header} entries in {name}")
            fn[key] = items
        if "returns" not in fn:
            raise error(f"Missing Returns in {name}")
        fn["behavior"] = behavior(name)
        if peek() == "  Complexity:":
            fn["complexity"] = behavior(name, "Complexity")
        fn["examples"] = examples(name)
        if kind == "Pure Function":
            fn["pure"] = True
        set_modes(fn, ownership, error)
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


def _arguments(module, tree, inputs, given, defaults=None):
    scripted = []

    def make(kind, value):
        base, _, inner = kind.partition("[")
        if base in tree["classes"] or base in tree.get("variants", {}):
            cls = tree["classes"].get(base)
            spec = cls or tree["variants"][base]
            members = spec["fields"] if cls else spec["cases"]
            args = list(split_types(inner[:-1])) if inner else []
            substitutions = dict(zip(spec["parameters"], args))

            def concrete(typ):
                return re.sub(IDENT, lambda m: substitutions.get(m[0], m[0]), typ)

            record = {field: make(concrete(members[field]), v) for field, v in value.items()}
            return getattr(module, base)(**record) if cls else record
        if inner:
            types = list(split_types(inner[:-1]))
            if base in ("List", "Tuple", "Pair", "Array", "Set", "Buffer", "View", "MutableView"):
                items = [make(types[i if base == "Pair" else 0], v) for i, v in enumerate(value)]
                if base == "Set":
                    return set(items)
                return tuple(items) if base in ("Tuple", "Pair") else items
            if base == "Reference":
                return make(types[0], value)
            if base == "Result":
                tag, payload = next(iter(value.items()))
                return {tag: make(types[0 if tag == "Ok" else 1], payload)}
            if base == "Optional":
                return None if value is None else make(types[0], value)
            if base == "Map":
                from promptc_types import NUMERIC
                return {(json.loads(k) if types[0] in NUMERIC or types[0] == "boolean" else k):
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
        if kind.partition("[")[0] in tree["classes"] and key not in given and (given or key not in (defaults or {})):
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
    return json.loads(json.dumps(value, default=lambda obj: sorted(obj) if isinstance(obj, set) else asdict(obj)))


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
                args, scripts = _arguments(module, tree, fn["inputs"], case["given"],
                                           tree.get("defaults", {}).get(name))
                from promptc_effects import call_checked
                result = call_checked(_call_example, getattr(module, name), args, fn)
                for path, expected in case["expect"].items():
                    actual = (_select(dict(zip(fn["inputs"], args)), path[6:])
                              if path.startswith("after.") else _select(result, path))
                    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
                        raise ValueError(f"{path}: expected {expected!r}, got {actual!r}")
                if any(s.choices or s.draws for s in scripts):
                    raise ValueError("unused scripted random values")
            except Exception as exc:
                raise ValueError(f"{name} example {i}: {exc}") from exc
            count += 1
    for name, decl in tree["classes"].items():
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
    declarations = {item.name: item for item in module.body if isinstance(item, (ast.ClassDef, ast.FunctionDef))}
    for name, fn in tree["functions"].items():
        func = declarations.get(name)
        if not isinstance(func, ast.FunctionDef) or [a.arg for a in func.args.args] != list(fn["inputs"]):
            raise ValueError(f"Wrong function signature {name}")
    from promptc_effects import check_effects
    check_effects(module, tree, filename, dependencies or {})
    pure = {name: fn for name, fn in tree["functions"].items() if fn.get("pure")}
    variables = set(tree.get("variables", {}))
    for dep, spec in (dependencies or {}).items():
        variables.update(dep + "." + key for key in spec.get("variables", {}))
    symbols = symtable.symtable(code, filename, "exec")
    if pure:
        _check_purity(module, symbols, declarations, pure, filename, variables)
    for name, decl in tree["classes"].items():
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
    header: bytes | None = None
    native_files: tuple[tuple[str, bytes], ...] = ()


def generate(args, tree, modules, rules, extras, target, options):
    if args.fixture:
        data = args.fixture.read_bytes()
        return data, {"provider": "offline fixture", "model": None, "sha256": digest(data)}
    instruction = INSTRUCTION
    feedback = getattr(args, "feedback", None)
    if options.get("adapter") in ("command", "node"):
        instruction = (f"Implement one {target} module. Return only the raw {options['extension']} source. "
                       "Use idiomatic types and the configured language guidance. Preserve the declared API. "
                       + options["guidance"])
    elif target not in SLUG:
        instruction = f"Implement one module in {target}. Preserve the declared API. Return raw source only."
    elif target in OBJECTS or "symbol" in options:
        instruction = (f"Implement the {target} module in a single source file. Return raw source only. "
                       "Match the exact C ABI in the private header. Use the configured symbol.")
    elif target != "Python":
        kind = "library" if tree.get("module") == "library" else "executable"
        if target == "C++" and kind == "library" and options.get("layout") != "split":
            kind = "header-only library"
        standard = "Rust " + options["edition"] if target == "Rust" else options["standard"]
        instruction = (f"Implement one {standard} {kind} using the standard library. "
                       "Return raw source. Preserve the API. Use native generics and optional values. "
                       "Use mod for sibling Rust modules and include sibling .hpp headers for C++.")
        if target == "C++" and kind == "library":
            instruction += f" Declare the public API in namespace {Path(args.source).stem}."
        if options.get("layout") == "split":
            module = Path(args.source).stem
            instruction = instruction.replace("Return raw source.", (
                'Return one JSON object with two string values, "hpp" and "cpp". '
                f'Declare the public API in {module}.hpp and include it from {module}.cpp. '
                'Keep helpers and any main entry point in the implementation.'))
            if options.get("header_spec"):
                instruction += " Follow the supplied header specification when writing the hpp file."
            if options.get("links"):
                instruction += " Call the listed private modules through their C ABI. They have their own source files."
        for path in [rules, *extras]:
            if path and (path == rules or path.suffix in (".rs", ".cpp")):
                instruction += (f"\nMatch the interface used by this test client ({path.name}). "
                                "Do not include the client in the response.\n" + path.read_text(encoding="utf-8"))
    from promptc_effects import guidance
    instruction += "\n" + PURITY_INSTRUCTION + guidance(tree, target, spell_type, parse_type)
    if options.get("protocol") == "json":
        from promptc_profiles import JSON_GUIDANCE
        instruction += JSON_GUIDANCE
    if "edit_functions" in options:
        instruction += ("\nEdit only the listed functions in the supplied current source."
                        " Preserve signatures and helpers outside the edit list. Return the full original file format.")
    instruction += ("\nFollow the AST visibility map. Expose public names to all callers, internal names"
                    " only within the named package and private names only inside this module."
                    " Access only the supplied interfaces of direct dependencies.")
    instruction += " Keep implementation helpers private. Honor the typed fields, defaults and read-only properties."
    instruction += "\nCompilation settings: " + json.dumps(options, ensure_ascii=False)
    if tree.get("exports"):
        instruction += "\nRe-export only the listed imported types. Their implementation files are in _stl/."
    if any(c["methods"] for c in tree["classes"].values()):
        instruction += "\nProvide generic types with empty constructors (new in Rust) and the listed methods."
        instruction += " Pure methods also preserve the receiver."
        if target == "C++":
            instruction += " Use namespace promptc for C++ collections."
    if tree.get("variants"):
        instruction += "\nVariants hold exactly one named case. Use a tagged union (Rust enum, C++ std::variant)."
        instruction += " In Python use a typed mapping with one tag key and its payload, or None for an empty case."
    if modules:
        instruction += "\nDependency interfaces follow.\n"
        instruction += json.dumps(modules, ensure_ascii=False)
        instruction += "\nImplement only the following module."
    if feedback:
        instruction += ("\nRepair the previous implementation. The specification and tests are immutable."
                        " Return the complete replacement in the original response format.\n"
                        + json.dumps(feedback) + "\nOriginal contract follows.")
    body = {"model": args.model, "stream": False, "options": {"temperature": 0},
            "prompt": instruction + "\n" + json.dumps(tree, ensure_ascii=False)}
    req = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=180) as response:
        result = json.load(response)
    return result["response"].encode(), {"provider": "local Ollama", "model": args.model,
            "reported_model": result.get("model"), "temperature": 0}


def example_count(tree):
    return sum(len(item["examples"]) for group in ("functions", "classes")
               for item in tree.get(group, {}).values())


def support_files(src, target, tree, project=None):
    """Return the test adapter, its auxiliary sources and the runtime assets."""
    if target not in PORTABLE:
        options = project.options(target, tree) if project else targets.profile(target)
        suite = src.with_name(src.stem + "_test" + options["extension"])
        return None, [suite] if suite.is_file() else [], []
    ext = {"Python": ".py", "Rust": ".rs", "C++": ".cpp"}[target]
    suite = src.with_name(src.stem + "_test" + ext)
    rules = next((p for p in (src.with_suffix(".rules.py"), src.with_name("rules.py"))
                  if p.is_file() and p != src.with_suffix(".py")), None)
    pages = [p for p in (src.with_suffix(".template.html"), src.with_suffix(".js"), src.with_suffix(".wgsl")) if p.is_file()]
    if target == "Python":
        return rules, [suite] if suite.is_file() else [], pages
    adapter = src.with_suffix(".native.py")
    if any(c["methods"] for c in tree["classes"].values()) and not adapter.exists():
        adapter = src.with_name("collections.native.py")
    assets = pages + [p for p in (src.with_name(src.stem + "_ui.py"),) if p.is_file()]
    # Native adapters may share a reference model with the Python suite.
    extras = [p for p in (suite, rules) if p and p.is_file()]
    return adapter if adapter.exists() else None, extras, assets


def compile_native(source, dest, standard, *, tests=False, link=()):
    """Compile an executable or test harness, or check a header-only library."""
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
            cmd.extend([str(source), *map(str, link), "-o", str(binary)])
    subprocess.run(cmd, check=True, timeout=120, stderr=subprocess.PIPE)
    return binary


def compile_module(tree, source, standard, link=()):
    if tree.get("module") == "library" and source.suffix == ".cpp":
        dest = source.with_suffix(".o")
        subprocess.run([os.getenv("CXX", "g++"), standard, "-c", str(source), "-o", str(dest)],
                       check=True, timeout=120, stderr=subprocess.PIPE)
        return dest
    if tree.get("module") == "library" and source.suffix == ".rs":
        dest = source.with_name(f"lib{source.stem}.rlib")
        subprocess.run([os.getenv("RUSTC", "rustc"), standard, "--crate-type=lib",
                        str(source), "-o", str(dest)], check=True, timeout=120, stderr=subprocess.PIPE)
        return dest
    return compile_native(source, source.parent, standard, link=link)


def stage(folder, output, code, header, modules, assets, native_files=()):
    candidate = folder / output.name
    candidate.write_bytes(code)
    if header is not None:
        candidate.with_suffix(".hpp").write_bytes(header)
    for name, data in native_files:
        (folder / name).write_bytes(data)
    for mod in modules.values():
        path = folder / mod.output
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mod.code)
        if mod.header is not None:
            path.with_suffix(".hpp").write_bytes(mod.header)
        for name, data in mod.native_files:
            (path.parent / name).write_bytes(data)
    for item in assets:
        shutil.copyfile(item, folder / item.name)
    return candidate


def standard_flag(target, options):
    if target == "Rust":
        return "--edition=" + options["edition"]
    if target == "C++":
        return "-std=" + options["standard"]
    return ""


def native_library(candidate, native, standard, suite=None):
    """Build a standalone archive or link the module and its native test client."""
    from promptc_native_sources import build_commands, execute
    sources = [candidate]
    output = candidate.with_suffix(".a")
    if suite is not None:
        client = candidate.parent / suite.name
        shutil.copyfile(suite, client)
        sources.append(client)
        output = client.with_suffix("")
    # Always create a fresh archive. Updating it in place can retain removed objects.
    with tempfile.TemporaryDirectory(dir=candidate.parent) as tmp:
        staged = Path(tmp) / output.name
        execute(build_commands(native, candidate.parent, sources, staged,
                               standard=standard.removeprefix("-std="), archive=suite is None))
        staged.replace(output)
    return output


def run_tests(tree, candidate, rules, extras, target, standard, link=(), native=None, structured=None):
    data = json.dumps(tree).encode("utf-8")
    python = [sys.executable, "-I", "-B"]
    def exercise(binary):
        if structured and structured.is_file():
            subprocess.run([*python, str(Path(__file__).with_name("promptc_trials.py")), str(binary),
                            target, str(structured)], input=data, check=True, timeout=180, stderr=subprocess.PIPE)

    if target == "Python":
        if example_count(tree):
            subprocess.run([*python, str(Path(__file__).resolve()), "_examples", str(candidate)],
                           input=data, check=True, timeout=30, stderr=subprocess.PIPE)
        if rules:
            subprocess.run([*python, str(rules), str(candidate)], input=data, check=True, timeout=60, stderr=subprocess.PIPE)
        elif not example_count(tree) and not (structured and structured.is_file()):
            print("No executable examples or external tests. Checked interface only.")
        exercise(candidate)
        return

    suite = next((p for p in extras if p.suffix in (".rs", ".cpp")), None)
    if native:
        if rules and not suite:
            raise ValueError("A native library adapter needs a C++ test client")
        binary = native_library(candidate, native, standard, suite)
    else:
        binary = compile_module(tree, candidate, standard, link)
    if suite and not native:
        staged_suite = candidate.parent / suite.name
        shutil.copyfile(suite, staged_suite)
        objects = [binary] if binary.suffix == ".o" else []
        binary = compile_native(staged_suite, candidate.parent, standard, tests=True, link=[*link, *objects])
    if rules:
        subprocess.run([*python, str(rules), str(binary), target], input=data, check=True, timeout=120, stderr=subprocess.PIPE,
                       env={**os.environ, "PROMPTC_STANDARD": standard})
    elif example_count(tree):
        raise ValueError("Native examples require a <name>.native.py adapter")
    elif suite:
        subprocess.run([str(binary)], check=True, timeout=60)
    else:
        print("Compiled successfully. No executable examples or native tests.")
    exercise(binary)


def publish(folder, files, lock, record):
    """Replace the lock last. Roll back a multi-file snapshot if a rename fails."""
    pending = {**files, lock: (json.dumps(record, indent=2) + "\n").encode()}
    backup = {}
    for path, data in pending.items():
        (folder / path.name).write_bytes(data)
    try:
        for path in pending:
            backup[path] = path.read_bytes() if path.exists() else None
            (folder / path.name).replace(path)
    except OSError:
        for path, data in backup.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(data)
        raise


def split_response(data):
    """A split C++ response owns exactly one header and its implementation."""
    files = json.loads(data)
    keys = ("cpp", "hpp")
    if (not isinstance(files, dict) or set(files) != set(keys)
            or any(not isinstance(v, str) or not v.strip() for v in files.values())):
        raise ValueError("Expected a JSON object with source strings for " + ", ".join(keys))
    return tuple(files[name].encode() for name in keys)


def run():
    if sys.argv[1:2] == ["_examples"]:
        _run_examples(json.load(sys.stdin.buffer), Path(sys.argv[2]))
        return

    if sys.argv[1:2] == ["coverage"]:
        from promptc_coverage import command
        return command(sys.argv[2:])
    if sys.argv[1:2] and sys.argv[1] in APPLICATION_ACTIONS:
        from promptc_audit import command
        return command(sys.argv[1:])
    from promptc_packages import package_command, default_source
    if package_command(sys.argv[1:]):
        return
    cli = argparse.ArgumentParser(description=__doc__,
                                  epilog="Workspace check: coverage [directory] [--json]. Application contract actions: " + ", ".join(APPLICATION_ACTIONS))
    cli.add_argument("--version", action="version", version="promptc " + VERSION)
    cli.add_argument("action", choices=["targets", "add-target", "run", "new", "add", "install", "lock", "diff", "generate", "plan", "sync", "compare", "benchmark", "tune", "ast", "check", "bindings", "type", "build", "verify", "test", "snapshot", "regenerate", "accept-authored"])
    cli.add_argument("source", nargs="?", help="prompt path, or a type expression for type")
    cli.add_argument("--function", help="select a function for ast or scoped regeneration")
    cli.add_argument("--helper", action="append", default=[], help="additional existing helper to regenerate")
    selection = cli.add_mutually_exclusive_group()
    selection.add_argument("--target", type=str.lower, help="language or alias (see promptc targets), or all")
    selection.add_argument("--instance", "--profile", help="named project instance, or all")
    providers = cli.add_mutually_exclusive_group()
    providers.add_argument("--fixture", type=Path, help="replay a saved target-language response")
    providers.add_argument("--model", help="installed model name for local Ollama")
    cli.add_argument("--attempts", type=int, default=3, help="maximum local model attempts, including the first")
    cli.add_argument("--retry-fixture", type=Path, action="append", default=[], help="next response for offline repair")
    cli.add_argument("--apply", action="store_true", help="test and publish the best tuning candidate")
    cli.add_argument("--json", action="store_true", help="print a machine-readable plan or diff")
    args = cli.parse_args()
    if args.action == "targets":
        folder = Path(args.source or ".").resolve()
        registry = workspace_languages(folder if folder.is_dir() else folder.parent)
        items = ([targets.profile(args.target, registry)] if args.target and args.target != "all"
                 else targets.profiles(registry).values())
        profiles = [targets.describe(item) for item in items]
        if args.json:
            print(json.dumps(profiles, indent=2))
        else:
            for item in profiles:
                missing = ", ".join(item["missing"])
                print(f"{item['slug']:14} {item['extension']:8} {item['name']:18} "
                      f"examples={item['examples']:14} " + ("missing " + missing if missing else ""))
        return
    if args.action == "diff":
        from promptc_changes import report
        report(args.source or "HEAD", args.json)
        return
    if args.action == "generate":
        args.action = "regenerate" if args.fixture or args.function else "sync"
    if not 1 <= args.attempts <= 10:
        cli.error("Choose between 1 and 10 attempts")
    if args.retry_fixture and not args.fixture:
        cli.error("--retry-fixture needs an initial --fixture")
    if args.apply and args.action != "tune":
        cli.error("--apply requires tune")
    if args.json and args.action != "plan":
        cli.error("--json requires plan, diff or targets")
    if args.instance and args.action in ("type", "ast"):
        cli.error("Type expressions and syntax trees are independent of instances")
    if args.function and args.action not in ("ast", "regenerate"):
        cli.error("--function requires ast, generate or regenerate")
    if args.helper and (not args.function or args.action != "regenerate"):
        cli.error("--helper requires a scoped regeneration")
    base = Path(args.source).resolve().parent if args.source and args.action != "type" else Path.cwd()
    languages = workspace_languages(base)
    if languages:
        targets.profiles(languages)  # Report malformed definitions before considering an unregistered draft.
    experimental = False
    profile = None
    if args.target and args.target != "all":
        try:
            profile = targets.profile(args.target, languages or None)
        except ValueError:
            experimental = True
    if experimental:
        if args.action not in ("build", "regenerate") or not (args.model or args.fixture):
            cli.error("Unregistered targets require build or regenerate with --model or --fixture for a draft")
        if not re.fullmatch("[a-z][a-z0-9_-]*", args.target):
            cli.error("Invalid target name")
    if not experimental and args.model and args.action not in ("regenerate", "sync", "plan", "build"):
        cli.error("Choose regenerate, build, sync or plan for --model")
    if not experimental and args.fixture and args.action != "regenerate":
        cli.error("--fixture is available for regenerate")
    if args.action == "type":
        if not args.source:
            cli.error("Specify a type, e.g. 'Queue[text]'")
        if profile and profile["name"] in PRIVATE_ONLY:
            cli.error("Private native modules take their exact types from the C ABI header")
        from promptc_effects import split_mode, parameter_type
        mode, value = split_mode(args.source)
        ref = parse_type(value)
        if profile:
            print(profile["name"], parameter_type(targets.spell_type(ref, profile), mode, profile["name"]))
        else:
            for target in SPELLINGS:
                print(target, parameter_type(spell_type(ref, target), mode, target))
        return
    src = Path(args.source) if args.source else default_source(Path.cwd())
    if src is None:
        prompts = list(Path(".").glob("*.prompt"))
        if len(prompts) != 1:
            cli.error("Specify a .prompt file when the directory has zero or multiple prompts")
        src = prompts[0]
    if src.suffix != ".prompt":
        cli.error("Expected a .prompt file")
    src = src.resolve()
    args.source = src
    text = src.read_text(encoding="utf-8")
    if args.action == "ast":
        tree = parse(text)
        if tree.get("kind") in {"contract", "section", "script", "asset", "source", "header", "test"}:
            from promptc_contracts import resolve, workspace as contract_workspace
            tree = resolve(contract_workspace(src), src, tree)
        if args.target:
            Project.find(src).instances(None, args.target, legacy_targets(text))
        if args.function:
            if args.function not in tree.get("functions", {}):
                cli.error(f"Unknown function {args.function}")
            selected = tree["functions"][args.function]
            if "visibility" in tree:
                selected = {"visibility": tree["visibility"][args.function], **selected}
            tree = {args.function: selected}
        print(json.dumps(tree, indent=2))
        return
    if args.action == "regenerate" and not (args.model or args.fixture):
        cli.error("Choose --model or --fixture")
    if "all" in (args.target, args.instance) and args.fixture:
        cli.error("Replay a fixture for a single target")
    if text.lstrip().startswith(("Contract:", "Section:")):
        if args.action != "check":
            cli.error("Use ast, check or an application contract action")
        from promptc_contracts import resolve, workspace as contract_workspace
        spec = resolve(contract_workspace(src), src)
        print("Checked", spec["kind"], spec["name"])
        return
    if re.match(r"^(Script|Test|Header|Asset|Source): ", text.lstrip()):
        if args.action != "check":
            cli.error("Use ast or check for file specifications")
        workspace = next((d for d in src.parents if (d / "promptc.toml").exists()), None)
        if not workspace:
            cli.error("A file specification needs a workspace")
        spec = file_specification(workspace, src)
        print("Checked", spec["kind"], spec["source"])
        return
    if text.lstrip().startswith(("Implementation:", "Tests:", "Benchmark:")):
        layer = parse(text)
        source = src.with_name((layer.get("implementation") or layer["module"]) + ".prompt")
        owner = load_module(source)
        if "implementation" in layer:
            from promptc_language import validate_strategy
            validate_strategy(src, layer, owner.tree)
        else:
            from promptc_trials import validate_suite
            validate_suite(layer, owner.tree, src)
            if layer["kind"] == "benchmark":
                from promptc_tune import validate_policy
                validate_policy(layer)
        if args.action == "check":
            print("Checked", src.name)
            return
        supported = {"tests": ("compare", "test"), "benchmark": ("benchmark", "tune")}
        if args.action not in supported.get(layer.get("kind"), ()):
            cli.error("Choose the owning module prompt for this action")
        src = args.source = source
    if text.lstrip().startswith("Binding "):
        if args.action != "check":
            cli.error("Use ast or check for bindings. Select the host prompt to snapshot a binding.")
        import promptc_bindings as bridge
        binding = bridge.parse_binding(text)
        name = binding["binding"]
        workspace = next((d for d in src.parents if (d / "promptc.toml").exists()), None)
        path = src.with_name(name + ".prompt")
        if workspace is not None and (workspace / "src" / path.name).is_file():
            path = workspace / "src" / path.name
        if path == src:
            raise ValueError(f"Expected a separate module prompt for {name}")
        library = load_module(path)
        if args.instance:
            choices = library.project.instances(args.instance, None, library.legacy)
            configured = (group.get(name, {}) for item, _ in choices for group in item.config.get("bindings", {}).values())
            if not any((library.project.root / entry.get("prompt", "")).resolve() == src for entry in configured):
                raise ValueError(f"Instance {args.instance} does not select this binding")
        bridge.render(name, library.api, binding)
        exported = bridge.bound_interface(name, library.api, binding)
        print("Checked binding", name, "public names:", ", ".join(sorted(public_names(exported))))
        return
    root = load_module(src)
    project = root.project
    if experimental:
        settings = (project.config or {}).get("targets", {}).get(args.target, {})
        imports = imports_for(root.tree, {k: d.api for k, d in root.deps.items()})
        draft, _ = generate(args, root.tree, imports, None, [], args.target, settings)
        path = project.root / "build" / "drafts" / args.target / f"{src.stem}.{args.target}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(draft)
        print("Unverified source draft only. No compiler, tests or lock for this backend.", path)
        return
    if args.action == "add-target":
        from promptc_profiles import add_target
        add_target(root, profile)
        return
    from promptc_browser import browser_instances, compose
    web = browser_instances(root, args)
    if web and args.instance != "all":
        compose(root, web[0], args)
        return
    if args.action in ("check", "bindings"):
        for instance in web:
            compose(root, instance, args)
        if args.instance or args.target or args.action == "bindings" or project.private:
            for selected, host in project.instances(args.instance, args.target, root.legacy):
                lines = binding_lines(root, selected, host)
                if args.action == "bindings":
                    print(f"{selected.name}/{selected.instance}")
                    print("\n".join(lines) or "No cross-language calls")
        if args.action == "check":
            print("Checked", src.name, "public names:", ", ".join(sorted(public_names(surface(root.tree)))))
        return
    chosen = project.instances(args.instance, args.target, root.legacy)
    if args.action == "plan":
        from promptc_plan import plan
        items = [step.describe() for selected, host in chosen for step in plan(root, selected, host, args.model)]
        for instance in web:
            # Ordinary instances above already account for their engine modules.
            items.append(compose(root, instance, args, collect=True)[-1])
        if args.json:
            print(json.dumps(items, indent=2))
        else:
            for row in items:
                scope = " (" + ", ".join(row["functions"]) + ")" if row["functions"] else ""
                print("{instance:12} {module:22} {target:10} {action:12} {reason}".format(**row) + scope)
        return
    for selected, host in chosen:
        target = selected.target_for(src.stem, host)
        if args.action in ("benchmark", "tune"):
            if target != "Python" or root.deps:
                cli.error("Benchmarking currently requires a standalone Python implementation")
            from promptc_tune import evaluate
            build(root, "verify", target, {}, selected, args)
            output = selected.paths(src, root.tree, target)[0]
            result = evaluate(root, output, selected.folder("build", target),
                              tune=args.action == "tune", apply=args.apply)
            if result:
                args.tuned = result
                build(root, "regenerate", target, {}, selected, args)
            continue
        if args.action == "compare":
            if target in OBJECTS:
                cli.error("Compare the bound library through its native client")
            suite = src.with_suffix(".test.prompt")
            if not suite.is_file() or not parse(suite.read_text()).get("reference"):
                cli.error("Comparison requires a .test.prompt with an independent Reference")
            build(root, "test", target, {}, selected, args)
            continue
        if args.action == "sync" or (args.action == "build" and args.model):
            synchronize(root, selected, host, args)
            if args.action == "sync":
                continue
        if args.action == "regenerate":
            if args.function:
                if args.function not in root.tree["functions"] or selected.is_native(src.stem):
                    raise ValueError("Select a declared portable function for scoped regeneration")
                if any(not n.isidentifier() or n in root.tree["functions"] for n in args.helper):
                    raise ValueError("Helpers must be undeclared function names")
                args.edit_functions = [args.function, *args.helper]
            repair(root, selected, target, args)
        else:
            build(root, args.action, target, {}, selected, args)
    for instance in web:
        compose(root, instance, args)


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
    if "functions" not in tree or {"binding", "kind", "implementation"} & tree.keys():
        raise ValueError("Only module prompts can be imported with Uses")
    deps = {name: load_module(project.dependency(src, name), cache, (*parents, src.stem))
            for name in tree.get("uses", [])}
    for name, dep in deps.items():
        if dep.project.private:
            raise ValueError(f"{name} is private to an instance. Use the public API of its caller.")
    imports = imports_for(tree, {name: surface(mod.api) if project.is_package(name) else mod.api
                                 for name, mod in deps.items()}, aliases=True)
    if not legacy:
        for name in public_names(surface(tree, tree)):
            if name.startswith("_"):
                raise ValueError(f"Public and Internal declarations cannot start with an underscore: {name}")
        validate(tree, imports, parse_type)
    mod = Module(src, source, tree, interface(tree, imports), deps, project, legacy)
    cache[src.stem] = mod
    return mod


def compiler_hash(target, mixed, native=False):
    parts = ["promptc.py", "promptc_contracts.py", "promptc_project.py", "promptc_types.py", "promptc_api.py",
             "promptc_language.py", "promptc_plan.py", "promptc_trials.py", "promptc_tune.py",
             "promptc_effects.py", "promptc_changes.py", "promptc_packages.py", "promptc_targets.py"]
    if target not in PORTABLE:
        parts.append("promptc_profiles.py")
    if target != "Python":
        parts.append("promptc_native_api.py")
    if mixed:
        parts.append("promptc_bindings.py")
    if native:
        parts.append("promptc_native_sources.py")
    return digest(b"\0".join(Path(__file__).with_name(name).read_bytes() for name in parts))


def binding_spec(project, settings, name, tree):
    import promptc_bindings as bridge
    path = (project.root / settings["prompt"]).resolve()
    if not path.is_relative_to(project.root):
        raise ValueError(f"Binding prompt must be in the workspace: {name}")
    source = path.read_bytes()
    spec = bridge.parse_binding(source.decode("utf-8"))
    wrapper = bridge.render(name, tree, spec)
    public = bridge.bound_interface(name, tree, spec)
    return public, wrapper, digest(source)


def file_specification(workspace, path, *, require_source=True):
    """A file under specs/ mirrors one source, including its exact extension."""
    from promptc_contracts import resolve
    spec = resolve(workspace, path)
    if "source" not in spec:
        raise ValueError(f"{path} must mirror a source file")
    target = workspace / spec["source"]
    if path != workspace / "specs" / (spec["source"] + ".prompt"):
        raise ValueError(f"{path} must mirror the declared source path")
    if (require_source and not target.is_file()) or not target.resolve().is_relative_to(workspace.resolve()):
        raise ValueError(f"Missing source for {path}")
    return spec


def native_interface(name, child, caller):
    """An instance link selects a callee but cannot widen its visibility."""
    if child.get("module") != "library" or set(child["functions"]) != {name}:
        raise ValueError(f"Expected a private module with function {name}")
    visible = surface(child, caller, name)
    if name not in visible["functions"]:
        raise ValueError(f"Native function {name} is not visible to its caller")
    return visible


def binding_lines(mod, project, host):
    """Report the same directed edges that determine staging and linking."""
    name = mod.path.stem
    lang = project.target_for(name, host)
    project.options(lang, mod.tree)
    bridges = project.bindings(name, mod.tree)
    lines = []
    for dep, edge in project.edges(name).items():
        dest = project.target_for(dep, host)
        prefix = f"{name} ({lang}) -> {dep} ({dest})"
        if dep in bridges:
            child = mod.deps[dep]
            public, _, _ = binding_spec(project, edge, dep, surface(child.api, mod.tree, dep))
            exports = ", ".join(sorted(public_names(public)))
            lines.append(f"{prefix} via pybind11 [{exports}]  {edge['prompt']} -> {dep}.bind.cpp")
        else:
            child = load_module(mod.path.with_name(dep + ".prompt"))
            native_interface(dep, child.api, mod.tree)
            lines.append(f"{prefix} via C ABI [{edge['symbol']}]  {name}.abi.h")
        lines.extend(binding_lines(child, project, host))
    return lines


def object_input(fn, given):
    """Native clients read scalars and row-major tensors in parameter order."""
    words = []

    def emit(value):
        if isinstance(value, list):
            for item in value:
                emit(item)
        else:
            words.append(str(value))

    for name, kind in fn["inputs"].items():
        data = given[name]
        if kind.startswith("Tensor["):
            dim = data
            while isinstance(dim, list):
                words.append(str(len(dim)))
                dim = dim[0]
        emit(data)
    return " ".join(words)


def run_object(module, options, candidate, suite, tree, build_only=False):
    """Compile a single implementation or link it to its own example client."""
    from promptc_native_sources import build_commands, execute, object_commands
    folder = candidate.parent
    spec = {module: options}
    if build_only:
        execute(object_commands(spec, folder))
        return candidate.with_suffix(".o")
    if not suite.is_file():
        raise ValueError(f"Expected a C ABI example client at {suite}")
    client = folder / suite.name
    shutil.copyfile(suite, client)
    binary = client.with_suffix("")
    execute(build_commands(spec, folder, [client], binary, standard="c++20"))
    for case in tree["functions"][module]["examples"]:
        args = object_input(tree["functions"][module], case["given"])
        result = subprocess.check_output([str(binary)], input=args, text=True, timeout=60)
        if json.loads(result) != case["expect"]["result"]:
            raise ValueError(f"Failed {module} example for {case['given']}")
    print("Passed", example_count(tree), "examples for", candidate.name)


def diagnostic(exc):
    detail = getattr(exc, "stderr", None) or ""
    if isinstance(detail, bytes):
        detail = detail.decode(errors="replace")
    return (str(exc) + "\n" + detail).strip()


def repair(mod, project, target, args):
    """Retry the candidate only. The same module and tests are used on every attempt."""
    request = copy(args)
    request.source = mod.path
    fixtures = [args.fixture, *args.retry_fixture]
    attempts = min(args.attempts, len(fixtures)) if args.fixture else args.attempts
    for attempt in range(1, attempts + 1):
        request.attempt = attempt
        request.previous = None
        if args.fixture:
            request.fixture = fixtures[attempt - 1]
        try:
            build(mod, "regenerate", target, {}, project, request)
            return
        except (SyntaxError, ValueError, subprocess.SubprocessError) as exc:
            if attempt == attempts or request.previous is None:
                raise
            request.feedback = {"diagnostic": diagnostic(exc)[-8000:], "previous": request.previous}
            print(f"{mod.path.stem}: retrying after attempt {attempt}: {str(exc)[:200]}", file=sys.stderr)


def synchronize(root, project, host, args):
    """Refresh stale modules once, leaves first. Restore all accepted files on failure."""
    from promptc_plan import plan
    steps = plan(root, project, host, args.model)
    if any(s.action == "regenerate" for s in steps) and not args.model:
        raise ValueError("Regeneration needed. Select a local --model or use accept-authored on edited modules")
    backup = {}
    try:
        for step in steps:
            mod, selected, target = step.module, step.project, step.target
            if step.action == "reuse":
                continue
            output, lock, _ = selected.paths(mod.path, mod.tree, target)
            paths = [output, lock, output.with_suffix(".hpp")]
            paths.extend(lock.parent / (name + ".bind.cpp") for name in selected.bindings(mod.path.stem, mod.tree))
            for path in paths:
                backup[path] = path.read_bytes() if path.is_file() else None
            if step.action == "regenerate":
                request = copy(args)
                request.edit_functions = step.functions
                repair(mod, selected, target, request)
            else:
                action = "accept-authored"
                if step.action == "relock" and json.loads(lock.read_bytes()).get("validation") == "source-only":
                    action = "snapshot"
                build(mod, action, target, {}, selected, args)
        build(root, "verify", project.target_for(root.path.stem, host), {}, project, args)
    except BaseException:
        for path, old in backup.items():
            if old is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.read_bytes() != old:
                path.write_bytes(old)
        raise


def build(mod, action, target, modules, project, args=None):
    """Verify selected dependencies even when only recording a source snapshot."""
    src, tree = mod.path, mod.tree
    bindings = project.bindings(src.stem, tree)
    if mod.legacy and project.config is None:
        project.selection(target, mod.legacy)
    options = project.options(target, tree)
    native = project.native_targets(src.stem)
    is_object = project.is_native(src.stem)
    if is_object:
        options = project.object_options(src.stem)
    deps = dict(mod.deps)
    if native:
        if target != "C++" or tree.get("module") != "library":
            raise ValueError("A private C ABI binding requires a C++ library")
        for name in native:
            deps[name] = load_module(src.with_name(name + ".prompt"))
    if is_object and (tree.get("module") != "library" or set(tree["functions"]) != {src.stem} or deps):
        raise ValueError(f"Expected a standalone private library with function {src.stem}")
    standard = standard_flag(target, options)
    if target == "Python" and action not in ("verify", "snapshot"):
        check_python(options)
    direct = {}
    for name, dep in deps.items():
        dep_target = project.target_for(name, target)
        if name in modules and modules[name].target != dep_target:
            raise ValueError(f"Conflicting language choices for {name}")
        if name not in modules and project.is_package(name):
            from promptc_packages import external_dependency
            modules[name] = external_dependency(project, name, dep, dep_target)
        if name not in modules:
            selected = dep.project
            if selected.name:
                # Siblings share this instance. A separate project like the STL
                # supplies its own matching single-language implementation.
                selected = (project if selected.name == project.name and selected.root == project.root
                            else selected.select_instance(selected.slug(dep_target)))
            modules[name] = build(dep, "verify", dep_target, modules, selected)
        direct[name] = modules[name]

    output, lock, relative = project.paths(src, tree, target)
    split = options.get("layout") == "split"
    if is_object:
        suite = src.with_name(f"{src.stem}_test.cpp")
        rules, extras, assets = None, [suite], []
    else:
        rules, extras, assets = support_files(src, target, tree, project)
    running = action == "run"
    if running:
        if is_object or tree.get("module") == "library":
            raise ValueError("Run a program entry point")
        action = "build"
    generic = target not in PORTABLE and not is_object
    pinned = action in ("verify", "build")
    if pinned:
        lock_bytes = lock.read_bytes()
        saved = json.loads(lock_bytes)
        provider = saved["generation"]
        level = saved.get("validation", "tested")
        if level not in ("source-only", "tested"):
            raise ValueError(f"Unknown validation level in {lock}")
    else:
        provider = {"provider": "authored source", "model": None}
        level = "source-only" if action == "snapshot" else "tested"

    imports = imports_for(tree, {name: dep.tree for name, dep in direct.items() if name not in native})
    imports.update({name: native_interface(name, direct[name].tree, tree) for name in native})
    glue, binding_records = {}, {}
    for name, settings in bindings.items():
        import promptc_bindings as bridge
        wrapper = lock.parent / f"{name}.bind.cpp"
        public, data, source_hash = binding_spec(project, settings, name, imports[name])
        if pinned and wrapper.read_bytes() != data:
            raise ValueError(f"Stale binding for {name}")
        imports[name] = public
        glue[wrapper] = data
        entry = {**settings, "prompt_sha256": source_hash, "wrapper_sha256": digest(data)}
        if level == "tested":
            entry["version"] = saved["bindings"][name]["version"] if action == "verify" else bridge.version()
        binding_records[name] = entry

    header = None
    native_files = ()
    context = dict(options)
    guidance, layers = strategy(src, tree, project.slug(target), options)
    if guidance:
        context["implementation"] = guidance
    if native or is_object:
        from promptc_native_sources import check_symbol
        if is_object:
            owner, symbol = project.native_caller(src.stem)
            context["symbol"] = symbol
        else:
            owner = src.stem
            context["links"] = project.edges(owner)
        abi = output.parent / f"{owner}.abi.h"
        abi_data = abi.read_bytes()
        native_files = ((abi.name, abi_data),)
        context["abi_header"] = {abi.name: abi_data.decode("utf-8")}
    if action == "regenerate":
        edits = getattr(args, "edit_functions", ())
        if edits:
            if not output.is_file() or not lock.is_file():
                raise ValueError("Scoped regeneration requires an existing snapshot")
            previous = output.read_bytes()
            latest = json.loads(lock.read_bytes())
            if latest["output_sha256"] != digest(previous):
                raise ValueError("Snapshot local edits before scoped regeneration")
            from promptc_changes import revisions
            current = revisions(tree, previous, target, guidance)
            pinned_functions = latest.get("functions", {})
            if (current.keys() != pinned_functions.keys() or any(
                    any(current[n][part] != pinned_functions[n].get(part)
                        for part in ("signature", "behavior", "strategy"))
                    for n in current.keys() - set(edits))):
                raise ValueError("Changes outside the selected functions require a full regeneration")
            context["edit_functions"] = list(edits)
            context["current_source"] = previous.decode()
        if split:
            header_name = output.with_suffix(".hpp").relative_to(project.root)
            spec = project.root / "specs" / (str(header_name) + ".prompt")
            if spec.is_file():
                context["header_spec"] = file_specification(project.root, spec, require_source=False)
        if output.is_relative_to(project.root):
            mirror = project.root / "specs" / (str(output.relative_to(project.root)) + ".prompt")
            if mirror.is_file():
                context["source_spec"] = file_specification(project.root, mirror, require_source=False)
        profile = src.with_suffix(".bench.prompt")
        if profile.is_file():
            context["benchmark"] = parse(profile.read_text(encoding="utf-8"))
        if getattr(args, "tuned", None):
            code, settings = args.tuned
            provider = {"provider": "autotune", "model": None, "settings": settings}
        else:
            code, provider = generate(args, tree, imports, rules, extras, target, context)
            args.previous = code.decode(errors="replace")
            if getattr(args, "attempt", 1) > 1:
                provider["attempts"] = args.attempt
        if split:
            code, header = split_response(code)
        if edits:
            from promptc_changes import splice
            if split:
                header = output.with_suffix(".hpp").read_bytes()
            code = splice(previous, code, target, edits)
    else:
        code = output.read_bytes()
        if split:
            header = output.with_suffix(".hpp").read_bytes()
    from promptc_plan import inputs
    from promptc_changes import revisions
    record = {
        "functions": revisions(tree, code, target, guidance, symbol if is_object else None),
        "inputs": inputs(mod, project, target, output, rules, extras, assets),
        "format": 6, "validation": level, "target": target, "source": src.name, "output": output.name,
        "source_sha256": digest(mod.source), "output_sha256": digest(code),
        "compiler_sha256": compiler_hash(target, bool(bindings), bool(native or is_object)), "settings": options,
        "contract_tests_sha256": digest(rules.read_bytes()) if rules else None,
        "example_count": example_count(tree), "generation": provider,
    }
    if layers:
        record["implementation_sha256"] = layers
    if project.instance:
        record.update(project=project.name, instance=project.instance, instance_sha256=project.instance_hash)
    if header is not None:
        record.update(header=output.with_suffix(".hpp").name, header_sha256=digest(header))
    if native or is_object:
        record.update(abi_header=abi.name, abi_header_sha256=digest(abi_data))
    if native:
        record["links"] = project.edges(src.stem)
    if is_object:
        record["symbol"] = symbol
    if extras or assets:
        record["support_sha256"] = {p.name: digest(p.read_bytes()) for p in extras + assets}
    if direct:
        record["dependency_locks_sha256"] = {name: d.lock_sha256 for name, d in direct.items()}
    if bindings:
        record["bindings"] = binding_records
    if pinned and record != saved:
        raise ValueError(f"Stale snapshot for {src.name} ({target})")

    if target == "Python":
        check(code, tree, output.name, imports)
        if not mod.legacy:
            check_python_api(ast.parse(code), tree, imports, output.name)
    elif is_object:
        check_symbol(options["language"], symbol, code, abi_data)
    elif generic:
        targets.check_source(code, tree, options, output.name)
    elif not mod.legacy:
        from promptc_native_api import check_native
        check_native(code, surface(tree, tree), imports, target, output.name, header=header)
        for name, settings in native.items():
            edge = project.edges(src.stem)[name]
            check_symbol(settings["language"], edge["symbol"], direct[name].code, abi_data, code)
    if args is None:
        if target == "Python" and not mod.legacy:
            code = python_public_module(code, surface(tree, tree))
        return _Dependency(mod.api, relative, code, digest(lock_bytes), target, header, native_files if native else ())
    if pinned:
        print(f"Verified {lock} ({level})", file=sys.stderr if running else sys.stdout)
        if action == "verify":
            return

    lock.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=lock.parent, prefix=STAGING_PREFIX) as tmp:
        folder = Path(tmp).resolve()
        if action == "snapshot":
            publish(folder, glue, lock, record)
            print("Recorded source-only snapshot", lock)
            return
        if action == "build":
            folder = project.folder("build", target) / relative.parent
            folder.mkdir(parents=True, exist_ok=True)
        staged_code = code
        if action == "build" and target == "Python" and not mod.legacy and tree.get("module") == "library":
            staged_code = python_public_module(code, surface(tree))
        candidate = stage(folder, output, staged_code, header, modules, assets, native_files)
        link = [folder / d.output for d in modules.values() if d.header is not None]
        for name in bindings:
            wrapper = lock.parent / f"{name}.bind.cpp"
            staged = folder / wrapper.name
            staged.write_bytes(glue[wrapper])
            opts = project.options("C++", direct[name].tree)
            implementation = folder / direct[name].output if direct[name].header is not None else None
            helpers = project.native_targets(name)
            extension = bridge.compile_extension(staged, name, opts["standard"], implementation, native=helpers)
            if action != "build":
                run_tests(imports[name], extension, None, [], "Python", "")
        if generic:
            for extra in extras:
                shutil.copyfile(extra, folder / extra.name)
        if action == "build":
            if generic:
                if running:
                    targets.run(candidate, tree, options, workspace=project.root)
                    return
                result = targets.build(candidate, tree, options, workspace=project.root)
            elif is_object:
                result = run_object(src.stem, options, candidate, suite, tree, build_only=True)
            elif native:
                result = native_library(candidate, native, standard)
            elif target == "Python":
                result = candidate
            else:
                result = compile_module(tree, candidate, standard, link)
            if running:
                command = [sys.executable, "-B", str(result)] if target == "Python" else [str(result)]
                subprocess.run(command, check=True)
            else:
                print("Built", result)
            return
        if generic:
            from promptc_profiles import test
            test(candidate, tree, options, project.root, src.with_suffix(".test.prompt"))
        elif is_object:
            run_object(src.stem, options, candidate, suite, tree)
        else:
            run_tests(tree, candidate, rules, extras, target, standard, link, native, src.with_suffix(".test.prompt"))
        if (candidate.read_bytes() != code or (split and candidate.with_suffix(".hpp").read_bytes() != header)
                or any((folder / name).read_bytes() != data for name, data in native_files)):
            raise ValueError("The staged source changed during testing")
        if action == "test":
            return
        files = dict(glue)
        if action == "regenerate":
            files[output] = code
            if split:
                files[output.with_suffix(".hpp")] = header
        publish(folder, files, lock, record)
        print("Accepted", output)


def main():
    try:
        run()
    except (ValueError, KeyError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(diagnostic(error))


if __name__ == "__main__":
    main()
