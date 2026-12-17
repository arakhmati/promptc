"""Resolve a prompt's public types and check JSON literals without running generated code."""

import json
from typing import NamedTuple


BUILTIN_ARITY = {
    "integer": 0, "text": 0, "boolean": 0, "real": 0, "none": 0, "Random": 0, "any": 0, "json": 0,
    "Optional": 1, "List": 1, "Tuple": 1, "Iterator": 1, "TypeOf": 1, "Pair": 2, "Map": 2,
}
_LITERALS = {"text": (str,), "integer": (int,), "boolean": (bool,), "none": (type(None),),
             "real": (int, float), "Random": (dict,)}


class _Type(NamedTuple):
    name: str
    args: tuple = ()
    module: str = ""


def validate(tree: dict, dependencies: dict[str, dict], parse_type) -> None:
    """Check a module against its direct dependencies. Leave every input tree unchanged."""
    sources = {"": tree, **dependencies}
    parameters = {}
    for module, source in sources.items():
        for name in source.get("structs", {}):
            parameters[module, name] = source.get("struct_parameters", {}).get(name, [])
        for name, item in source.get("types", {}).items():
            parameters[module, name] = item.get("parameters", [])

    def imported(name, where):
        matches = [mod for mod in dependencies if (mod, name) in parameters and not name.startswith("_")]
        if len(matches) > 1:
            choices = ", ".join(f"{mod}.{name}" for mod in matches)
            raise ValueError(f"{where}: ambiguous type {name}, qualify it as {choices}")
        if not matches:
            raise ValueError(f"{where}: unknown type {name}, check declarations and Uses")
        return matches[0]

    def resolve(text, where, bindings, owner=""):
        def visit(ref):
            raw = ref["name"]
            args = tuple(visit(arg) for arg in ref["arguments"])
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

    def fields(ref, where, properties=False):
        # Expand records only when inspecting a value or path, so recursive types terminate.
        source = sources[ref.module]
        raw = source.get("structs", {}).get(ref.name)
        if raw is None:
            raw = source.get("types", {}).get(ref.name, {}).get("fields")
        if raw is None:
            return None
        bindings = dict(zip(parameters[ref.module, ref.name], ref.args))
        if properties:
            raw = raw | source.get("properties", {}).get(ref.name, {})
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
        if ref.name in ("integer", "real", "boolean"):
            try:
                value = json.loads(key)
            except ValueError:
                pass
        check(value, ref, f"{where} key {key!r}")

    def check(value, ref, where):
        name, args, module = ref
        if name in ("any", "json"):
            return
        if name == "Optional":
            if value is not None:
                check(value, args[0], where)
            return
        if name in ("List", "Tuple", "Iterator", "Pair") and isinstance(value, list):
            if name == "Pair" and len(value) != 2:
                raise ValueError(f"{where}: Pair needs two items")
            for i, item in enumerate(value):
                check(item, args[i if name == "Pair" else 0], f"{where}[{i}]")
            return
        if name == "Map" and isinstance(value, dict):
            for key, item in value.items():
                map_key(key, args[0], where)
                check(item, args[1], f"{where}[{key!r}]")
            return
        if isinstance(value, dict):
            declared = fields(ref, where)
            if declared is not None:
                defaults = sources[module].get("defaults", {}).get(name, {})
                check_fields(value, declared, defaults, where)
                return
        if type(value) not in _LITERALS.get(name, ()):
            raise ValueError(f"{where}: expected {name}, got {value!r}")

    def result_type(ref, path, where):
        if path == "result":
            return ref
        for key in path.split("."):
            while ref.name == "Optional":
                ref = ref.args[0]
            if ref.name in ("json", "any"):
                return ref
            if ref.name == "Map":
                map_key(key, ref.args[0], where)
                ref = ref.args[1]
            else:
                declared = fields(ref, where, properties=True)
                if not declared or key not in declared:
                    raise ValueError(f"{where}: unknown result field {path} on {ref.name}")
                ref = declared[key]
        return ref

    def declarations(items, name, bindings):
        return {k: resolve(v, f"{name}.{k}", bindings) for k, v in items.items()}

    def signature(fn, name, bindings):
        return (declarations(fn["inputs"], name, bindings),
                resolve(fn["returns"], f"{name} return", bindings))

    def defaults_for(name, declared):
        defaults = tree.get("defaults", {}).get(name, {})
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

    # Unbound parameters are abstract until an example supplies a concrete type.
    def abstract(names):
        return dict.fromkeys(names, _Type("any"))

    for name in tree.get("exports", []):
        imported(name, "Exports")
    for group in ("constants", "variables"):
        for name, item in tree.get(group, {}).items():
            ref = resolve(item["type"], name, {})
            if "value" in item:
                check(item["value"], ref, name)
            elif group == "constants":
                raise ValueError(f"{name}: missing constant value")
    for name, items in tree.get("structs", {}).items():
        bindings = abstract(parameters["", name])
        defaults_for(name, declarations(items, name, bindings))
        declarations(tree.get("properties", {}).get(name, {}), name, bindings)
    for name, fn in tree.get("functions", {}).items():
        inputs, returns = signature(fn, name, abstract(fn.get("parameters", [])))
        defaults = defaults_for(name, inputs)
        for i, case in enumerate(fn["examples"], 1):
            where = f"{name} example {i}"
            given = case["given"]
            if len(inputs) == 1:
                key, ref = next(iter(inputs.items()))
                if key not in given and (given or key not in defaults) and fields(ref, where) is not None:
                    given = {key: given}
            check_fields(given, inputs, defaults, where)
            for path, value in case["expect"].items():
                check(value, result_type(returns, path, where), f"{where}.{path}")
    for name, item in tree.get("types", {}).items():
        bindings = abstract(parameters["", name])
        defaults_for(name, declarations(item.get("fields", {}), name, bindings))
        for method, fn in item["methods"].items():
            signature(fn, f"{name}.{method}", bindings)
        for i, case in enumerate(item["examples"], 1):
            method_example(name, item["methods"], case, f"{name} example {i}")
