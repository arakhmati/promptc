"""Resolve a prompt's public types and check JSON literals without running generated code."""

import json
from typing import NamedTuple


INTEGER_RANGES = {}
for bits in (8, 16, 32, 64):
    INTEGER_RANGES[f"int{bits}"] = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1)
    INTEGER_RANGES[f"uint{bits}"] = (0, (1 << bits) - 1)
FLOAT_MAX = {
    "float16": 65504.0, "bfloat16": float.fromhex("0x1.fep+127"),
    "float32": float.fromhex("0x1.fffffep+127"), "float64": float.fromhex("0x1.fffffffffffffp+1023"),
}
NUMERIC = {"integer", "real", *INTEGER_RANGES, *FLOAT_MAX}
# Half-width declarations use wider carriers on standard-library targets.
FIXED_SCALARS = {
    "Python": {**dict.fromkeys(INTEGER_RANGES, "int"), **dict.fromkeys(FLOAT_MAX, "float")},
    "Rust": {**{name: name[0] + name.split("int")[1] for name in INTEGER_RANGES},
             **dict.fromkeys(FLOAT_MAX, "f32"), "float64": "f64"},
    "C++": {**{name: f"std::{name}_t" for name in INTEGER_RANGES},
            **dict.fromkeys(FLOAT_MAX, "float"), "float64": "double"},
}

BUILTIN_ARITY = {
    "text": 0, "Path": 0, "boolean": 0, "none": 0, "Random": 0, "any": 0, "json": 0,
    "Optional": 1, "List": 1, "Tuple": 1, "Iterator": 1, "TypeOf": 1, "Pair": 2, "Map": 2,
    **dict.fromkeys(NUMERIC, 0),
    "Array": 2, "Set": 1, "Buffer": 1, "MutableView": 1, "Reference": 1,
}
# Older modules already declare classes named View and variants named Result.
# Resolve their arity in the declaring scope, after imports are available.
_CONTEXTUAL = {"View": 1, "Result": 2}
_LITERALS = {"text": (str,), "Path": (str,), "integer": (int,), "boolean": (bool,), "none": (type(None),),
             "real": (int, float), "Random": (dict,)}


class _Type(NamedTuple):
    name: str
    args: tuple = ()
    module: str = ""


def validate(tree: dict, dependencies: dict[str, dict], parse_type) -> None:
    """Check a module against its direct dependencies. Leave every input tree unchanged."""
    sources = {"": tree, **dependencies}
    dimensions = {}
    parameters = {}
    for module, source in sources.items():
        for group in ("classes", "variants", "traits"):
            for name, item in source.get(group, {}).items():
                parameters[module, name] = item["parameters"]

    def imported(name, where):
        matches = [mod for mod in dependencies if (mod, name) in parameters and not name.startswith("_")]
        if len(matches) > 1:
            choices = ", ".join(f"{mod}.{name}" for mod in matches)
            raise ValueError(f"{where}: ambiguous type {name}, qualify it as {choices}")
        if not matches:
            raise ValueError(f"{where}: unknown type {name}, check declarations and Uses")
        return matches[0]

    def resolve(text, where, bindings, owner=""):
        def dimension(ref):
            name = ref["name"]
            if name.isdecimal():
                return int(name)
            param = bindings.get(name)
            if not param or param.name != "any" or not param.args:
                raise ValueError(f"{where}: expected a positive dimension or a declared dimension parameter, got {name}")
            return param.args[0]

        def visit(ref):
            raw = ref["name"]
            children = ref["arguments"]
            if raw in ("Array", "Tensor"):
                element = visit(children[0])
                if raw == "Tensor":
                    if element.name == "any" and element.args:
                        # A generic element still requires a numeric example.
                        element = _Type("real")
                    if element.name not in NUMERIC:
                        raise ValueError(f"{where}: Tensor requires a numeric element type, got {element.name}")
                return _Type(raw, (element, *map(dimension, children[1:])))
            args = tuple(visit(arg) for arg in children)
            module, _, name = raw.rpartition(".")
            if raw in bindings:
                if args:
                    raise ValueError(f"{where}: type parameter {raw} takes no arguments")
                return bindings[raw]
            if raw == "Callable":
                if not args:
                    raise ValueError(f"{where}: Callable needs at least a return type")
                return _Type(raw, args)
            if raw in BUILTIN_ARITY:
                count = BUILTIN_ARITY[raw]
            elif raw in _CONTEXTUAL and not any((mod, raw) in parameters for mod in (owner, *dependencies)):
                count = _CONTEXTUAL[raw]
            else:
                if module:
                    if name.startswith("_") or (module, name) not in parameters:
                        raise ValueError(f"{where}: unknown public type {raw}")
                elif (owner, name) in parameters:
                    module = owner
                else:
                    module = imported(name, where)
                count = len(parameters[module, name])
            if len(args) != count:
                raise ValueError(f"{where}: {raw} expects {count} type argument(s), got {len(args)}")
            return _Type(name, args, module)

        if not isinstance(text, str):
            raise ValueError(f"{where}: expected a type name")
        try:
            ref = parse_type(text)
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        return visit(ref)

    def members(ref, where, *, path=False):
        # Resolve one level at a time so recursive classes and variants terminate.
        source = sources[ref.module]
        if ref.name in source.get("classes", {}):
            item = source["classes"][ref.name]
            raw = item["fields"]
            if path:
                raw = raw | item["properties"]
        elif ref.name in source.get("variants", {}):
            raw = source["variants"][ref.name]["cases"]
        elif ref.name == "Result":
            return dict(zip(("Ok", "Err"), ref.args))
        else:
            return None
        bindings = dict(zip(parameters[ref.module, ref.name], ref.args))
        return {k: resolve(v, f"{where}.{k}", bindings, ref.module) for k, v in raw.items()}

    def check_fields(data, declared, defaults, where):
        for key, value in data.items():
            if key not in declared:
                raise ValueError(f"{where}: unknown field or input {key}")
            check(value, declared[key], f"{where}.{key}")
        for key in declared:
            if key not in data and key not in defaults:
                raise ValueError(f"{where}: missing field or input {key}")

    def map_key(key, ref, where):
        # Numeric and boolean keys use their JSON spelling in an object.
        value = key
        if ref.name in NUMERIC or ref.name == "boolean":
            try:
                value = json.loads(key)
            except ValueError:
                pass
        check(value, ref, f"{where} key {key!r}")

    def check_shape(value, ref, where, axis=1):
        rank = len(ref.args) - 1
        if axis > rank:
            if ref.name == "Tensor" and isinstance(value, list):
                raise ValueError(f"{where}: expected Tensor rank {rank}, got another axis")
            check(value, ref.args[0], where)
            return
        if not isinstance(value, list):
            raise ValueError(f"{where}: expected {ref.name} rank {rank}, missing axis {axis}")
        dim = ref.args[axis]
        size = len(value)
        if not size:
            raise ValueError(f"{where}: {ref.name} dimension {dim} must be positive")
        expected = dim if isinstance(dim, int) else dimensions.setdefault(dim, size)
        if size != expected:
            raise ValueError(f"{where}: {ref.name} shape at axis {axis} ({dim}): expected {expected}, got {size}")
        for i, item in enumerate(value):
            check_shape(item, ref, f"{where}[{i}]", axis + 1)

    def check(value, ref, where):
        name, args, module = ref
        if name in ("any", "json"):
            return
        if name in INTEGER_RANGES:
            low, high = INTEGER_RANGES[name]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{where}: expected {name} in range [{low}, {high}], got {value!r}")
            return
        if name in FLOAT_MAX:
            if type(value) not in (int, float) or not abs(value) <= FLOAT_MAX[name]:
                raise ValueError(f"{where}: expected finite {name} in range ±{FLOAT_MAX[name]}, got {value!r}")
            return
        if name in ("Array", "Tensor"):
            check_shape(value, ref, where)
            return
        if name in ("Optional", "Reference"):
            if value is not None or name == "Reference":
                check(value, args[0], where)
            return
        if (name in ("List", "Tuple", "Iterator", "Pair", "Buffer", "View", "MutableView", "Set")
                and isinstance(value, list) and (module, name) not in parameters):
            if name == "Pair" and len(value) != 2:
                raise ValueError(f"{where}: Pair needs two items")
            seen = set()
            for i, item in enumerate(value):
                check(item, args[i if name == "Pair" else 0], f"{where}[{i}]")
                if name == "Set":
                    key = json.dumps(item, sort_keys=True) if isinstance(item, (list, dict)) else item
                    if key in seen:
                        raise ValueError(f"{where}[{i}]: duplicate Set element {item!r}")
                    seen.add(key)
            return
        if name == "Map" and isinstance(value, dict):
            for key, item in value.items():
                map_key(key, args[0], where)
                check(item, args[1], f"{where}[{key!r}]")
            return
        if name in sources[module].get("variants", {}) or (name == "Result" and (module, name) not in parameters):
            if not isinstance(value, dict) or len(value) != 1:
                raise ValueError(f"{where}: expected exactly one case of {name}, got {value!r}")
            tag, payload = next(iter(value.items()))
            cases = members(ref, where)
            if tag not in cases:
                raise ValueError(f"{where}: unknown case {tag} of {name}")
            check(payload, cases[tag], f"{where}.{tag}")
            return
        if isinstance(value, dict) and name in sources[module].get("classes", {}):
            defaults = sources[module].get("defaults", {}).get(name, {})
            check_fields(value, members(ref, where), defaults, where)
            return
        if type(value) not in _LITERALS.get(name, ()):
            raise ValueError(f"{where}: expected {name}, got {value!r}")

    def result_type(ref, path, where):
        if path == "result":
            return ref
        for key in path.split("."):
            while ref.name in ("Optional", "Reference"):
                ref = ref.args[0]
            if ref.name in ("json", "any"):
                return ref
            if ref.name == "Map":
                map_key(key, ref.args[0], where)
                ref = ref.args[1]
            else:
                declared = members(ref, where, path=True)
                if not declared or key not in declared:
                    raise ValueError(f"{where}: unknown result field {path} on {ref.name}")
                ref = declared[key]
        return ref

    def declarations(items, name, bindings, owner=""):
        return {k: resolve(v, f"{name}.{k}", bindings, owner) for k, v in items.items()}

    def signature(fn, name, bindings, owner=""):
        inputs = declarations(fn["inputs"], name, bindings, owner)
        for key, mode in fn.get("ownership", {}).items():
            ref = inputs[key]
            if mode in ("mutate", "take") and ref.name in ("View", "Reference") and (
                    ref.module, ref.name) not in parameters:
                raise ValueError(f"{name}.{key}: cannot {mode} a read-only {ref.name}")
        return inputs, resolve(fn["returns"], f"{name} return", bindings, owner)

    def check_modifies(fn, name, inputs):
        for path in fn.get("modifies", ()):
            root, *fields = path.split(".")
            where = f"{name} Modifies {path}"
            if root in inputs:
                ref = inputs[root]
            elif root in tree.get("variables", {}):
                ref = resolve(tree["variables"][root]["type"], where, {})
            else:
                raise ValueError(f"{where}: expected an input or a module variable")
            for field in fields:
                while ref.name == "Optional":
                    ref = ref.args[0]
                if ref.name not in sources[ref.module].get("classes", {}):
                    raise ValueError(f"{where}: {ref.name} has no writable fields")
                declared = members(ref, where)
                if field not in declared:
                    raise ValueError(f"{where}: unknown or read-only field {field} on {ref.name}")
                ref = declared[field]

    def check_implements(name, cls, bindings):
        for raw in cls.get("implements", ()):
            ref = resolve(raw, f"{name} Implements", bindings)
            trait = sources[ref.module].get("traits", {}).get(ref.name)
            if not trait:
                raise ValueError(f"{name} Implements {raw}: expected a trait")
            params = dict(zip(trait["parameters"], ref.args))
            for method, required in trait["methods"].items():
                where = f"{name}.{method} implementing {raw}"
                supplied = cls["methods"].get(method)
                if not supplied:
                    raise ValueError(f"{where}: missing method")
                if required.get("pure") and not supplied.get("pure"):
                    raise ValueError(f"{where}: expected a Pure method")
                actual = signature(supplied, where, bindings)
                expected = signature(required, where, params, ref.module)
                if actual != expected or list(actual[0]) != list(expected[0]):
                    raise ValueError(f"{where}: method signature does not match the trait")
                if supplied.get("ownership") != required.get("ownership"):
                    raise ValueError(f"{where}: parameter ownership does not match the trait")

    def defaults_for(name, declared):
        defaults = tree.get("defaults", {}).get(name, {})
        dimensions.clear()
        for key, value in defaults.items():
            if key not in declared:
                raise ValueError(f"{name}: unknown default {key}")
            check(value, declared[key], f"{name}.{key} default")
        return defaults

    def method_example(name, methods, case, where):
        given, expect = case["given"], case["expect"]
        ref = resolve(given.get("type", name), where, {})
        if ref.name != name or ref.module:
            raise ValueError(f"{where}: expected a concrete {name}")
        bindings = dict(zip(parameters["", name], ref.args))
        calls, results = given.get("calls"), expect.get("results")
        if (given.keys() - {"type", "calls"} or expect.keys() != {"results"}
                or not isinstance(calls, list) or not isinstance(results, list) or len(calls) != len(results)):
            raise ValueError(f"{where}: expected calls and one result per call")
        for i, (call, value) in enumerate(zip(calls, results), 1):
            if not isinstance(call, list) or not call or not isinstance(call[0], str) or call[0] not in methods:
                raise ValueError(f"{where} call {i}: unknown method in {call!r}")
            path = f"{where} call {i} {call[0]}"
            inputs, result = signature(methods[call[0]], path, bindings)
            if len(call) != len(inputs) + 1:
                raise ValueError(f"{path}: expected {len(inputs)} argument(s)")
            for (key, kind), arg in zip(inputs.items(), call[1:]):
                check(arg, kind, f"{path}.{key}")
            check(value, result, f"{path} result")

    # Preserve a symbolic name through substitutions such as Box[H]. It is
    # unconstrained in type position and bound to a length in dimension position.
    def abstract(names):
        return {name: _Type("any", (name,)) for name in names}

    for name in tree.get("exports", []):
        imported(name, "Exports")
    for group in ("constants", "variables"):
        for name, item in tree.get(group, {}).items():
            ref = resolve(item["type"], name, {})
            if "value" in item:
                check(item["value"], ref, name)
            elif group == "constants":
                raise ValueError(f"{name}: missing constant value")
    for name, item in tree.get("variants", {}).items():
        declarations(item["cases"], name, abstract(item["parameters"]))
    for name, item in tree.get("traits", {}).items():
        for key, fn in item["methods"].items():
            signature(fn, f"{name}.{key}", abstract(item["parameters"]))
    for name, fn in tree.get("functions", {}).items():
        inputs, returns = signature(fn, name, abstract(fn.get("parameters", [])))
        check_modifies(fn, name, inputs)
        defaults = defaults_for(name, inputs)
        for i, case in enumerate(fn["examples"], 1):
            dimensions.clear()
            where = f"{name} example {i}"
            given = case["given"]
            if len(inputs) == 1:
                key, ref = next(iter(inputs.items()))
                if (key not in given and (given or key not in defaults)
                        and ref.name in sources[ref.module].get("classes", {})):
                    given = {key: given}
            check_fields({**defaults, **given}, inputs, defaults, where)
            for path, value in case["expect"].items():
                if path.startswith("after."):
                    key, _, field = path[6:].partition(".")
                    if key not in inputs:
                        raise ValueError(f"{where}: unknown input {key} in {path}")
                    expected = result_type(inputs[key], field or "result", where)
                else:
                    expected = result_type(returns, path, where)
                check(value, expected, f"{where}.{path}")
    for name, item in tree.get("classes", {}).items():
        bindings = abstract(parameters["", name])
        defaults_for(name, declarations(item["fields"], name, bindings))
        declarations(item["properties"], name, bindings)
        for method, fn in item["methods"].items():
            signature(fn, f"{name}.{method}", bindings)
        check_implements(name, item, bindings)
        for i, case in enumerate(item["examples"], 1):
            dimensions.clear()
            method_example(name, item["methods"], case, f"{name} example {i}")
