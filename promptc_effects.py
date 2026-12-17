"""Ownership and effect contracts for typed declarations and Python examples."""
import ast
from copy import deepcopy
from dataclasses import fields, is_dataclass


def split_mode(text):
    """Separate the optional English parameter mode from a name or type."""
    word, separator, rest = text.partition(" ")
    if separator and word in ("Borrow", "Mutate", "Take"):
        return word.lower(), rest
    return None, text


def set_modes(fn, explicit, error):
    """Normalize the contract only when it was given, preserving older ASTs."""
    if not explicit and "modifies" not in fn and "effects" not in fn:
        return
    modes = {key: explicit.get(key, "borrow") for key in fn["inputs"]}
    for path in fn.get("modifies", ()):
        parts = path.split(".")
        if not all(p.isidentifier() for p in parts):
            raise error(f"Invalid Modifies path {path}")
        name = parts[0]
        if name in fn["inputs"]:
            if explicit.get(name, "mutate") != "mutate":
                raise error(f"Modifies conflicts with {explicit[name]} on {name}")
            modes[name] = "mutate"
    if fn.get("pure") and any(mode != "borrow" for mode in modes.values()):
        raise error("Pure parameters can only be borrowed")
    fn["ownership"] = modes


def parameter_type(spelling, mode, target):
    """Render an input's passing convention separately from its value type."""
    if not mode or target == "Python":
        return spelling
    if target == "Rust":
        if mode == "borrow" and spelling.startswith("&mut "):
            return "&" + spelling[5:]
        if spelling.startswith("&"):
            return spelling
        return {"borrow": "&", "mutate": "&mut ", "take": ""}[mode] + spelling
    if target == "C++":
        if spelling.startswith("std::span<"):
            if mode == "borrow" and not spelling.startswith("std::span<const "):
                return spelling.replace("std::span<", "std::span<const ", 1)
            return spelling
        if spelling.endswith("&"):
            return spelling
        return {"borrow": f"const {spelling}&", "mutate": spelling + "&", "take": spelling}[mode]
    return spelling


def guidance(tree, target, spell_type, parse_type):
    lines = []
    if tree.get("traits") or any(item.get("implements") for item in tree["classes"].values()):
        representation = {"Python": "typing.Protocol classes", "Rust": "traits and impl blocks",
                          "C++": "concepts or abstract interface classes"}.get(target, "interfaces")
        lines.append(f"Use {representation} for trait declarations. Respect each class's implements list.")
    signatures = dict(tree["functions"])
    for group in ("classes", "traits"):
        for name, item in tree.get(group, {}).items():
            signatures.update({f"{name}.{key}": fn for key, fn in item["methods"].items()})
    contracts = {name: fn for name, fn in signatures.items() if "ownership" in fn}
    if contracts:
        lines.append("Borrow preserves caller data. Mutate grants writes only to listed paths, or to"
                     " the entire parameter if no path restricts it. Take transfers ownership."
                     " Respect declared effects. Preserve all other inputs and state.")
        if target in ("Python", "Rust", "C++"):
            for name, fn in contracts.items():
                for key, mode in fn["ownership"].items():
                    typ = spell_type(parse_type(fn["inputs"][key]), target)
                    lines.append(f"{name}.{key} ({mode}) uses {parameter_type(typ, mode, target)}.")
    return "".join("\n" + line for line in lines)


def _protected(value, paths):
    """Snapshot all fields outside granted paths, ignoring identity of copied records."""
    if "" in paths:
        return None
    if is_dataclass(value):
        value = {item.name: getattr(value, item.name) for item in fields(value)}
    elif hasattr(value, "__dict__"):
        value = vars(value)
    if isinstance(value, dict):
        return {key: _protected(item, {p.partition(".")[2] for p in paths if p.partition(".")[0] == key})
                for key, item in value.items() if key not in paths}
    if isinstance(value, (list, tuple)):
        return [_protected(v, set()) for v in value]
    return deepcopy(value)


def _grants(fn):
    paths = set(fn.get("modifies", ()))
    for key, mode in fn["ownership"].items():
        if mode == "take" or (mode == "mutate" and not any(p.startswith(key + ".") for p in paths)):
            paths.add(key)
    return paths


def call_checked(call, func, args, fn):
    if "ownership" not in fn:
        return call(func, args, fn.get("pure"))
    values = dict(zip(fn["inputs"], args))
    paths = _grants(fn)
    before = _protected(values, paths)
    result = call(func, args, fn.get("pure"))
    after = _protected(values, paths)

    def difference(a, b, prefix=""):
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a.keys() | b.keys():
                path = f"{prefix}.{key}" if prefix else str(key)
                if key not in a or key not in b:
                    return path
                if a[key] != b[key]:
                    return difference(a[key], b[key], path)
        return prefix

    if before != after:
        raise ValueError(f"Modified protected input {difference(before, after)}")
    return result


_MUTATORS = {"append", "extend", "remove", "clear", "insert", "reverse", "sort", "pop", "push",
             "update", "setdefault", "add", "discard", "popitem", "shuffle", "enqueue", "dequeue"}


def check_effects(module, tree, filename, dependencies):
    """Diagnose straightforward Python violations. Dynamic paths remain example-tested."""
    functions = dict(tree.get("functions", {}))
    for dep, spec in dependencies.items():
        functions.update({f"{dep}.{key}": fn for key, fn in spec.get("functions", {}).items()})
    methods = [fn for item in tree.get("classes", {}).values() for fn in item["methods"].values()]
    if not any("ownership" in fn for fn in (*functions.values(), *methods)):
        return
    for node in module.body:
        if isinstance(node, ast.ImportFrom) and node.module in dependencies:
            for entry in node.names:
                name = f"{node.module}.{entry.name}"
                if name in functions:
                    functions[entry.asname or entry.name] = functions[name]
        if isinstance(node, ast.Import):
            for entry in node.names:
                if entry.name in dependencies and entry.asname:
                    for key, fn in dependencies[entry.name].get("functions", {}).items():
                        functions[f"{entry.asname}.{key}"] = fn

    class Access(ast.NodeVisitor):
        def __init__(self, node, fn):
            self.name = node.name
            self.modes = fn.get("ownership", {})
            self.protected = set(fn["inputs"]) | set(tree.get("variables", {}))
            self.aliases = {key: key for key in self.protected}
            self.granted = _grants(fn) if "ownership" in fn else (set() if fn.get("pure") else None)
            self.effects = fn.get("effects", ())
            self.moved = set()
            for stmt in node.body:
                self.visit(stmt)

        def reject(self, node, message):
            raise ValueError(f"{filename}:{node.lineno}: {self.name}: {message}")

        def path(self, node):
            if isinstance(node, ast.Name):
                return self.aliases.get(node.id)
            if isinstance(node, ast.Subscript):
                return self.path(node.value)
            if isinstance(node, ast.Attribute):
                root = self.path(node.value)
                if root:
                    return f"{root}.{node.attr}"

        def write(self, node, path):
            if self.granted is None or not path or path.partition(".")[0] not in self.protected:
                return
            if not any(path == p or path.startswith(p + ".") for p in self.granted):
                self.reject(node, f"write to {path} requires Mutate or Modifies")

        def effect(self, node, action, resource=None):
            if self.granted is None:
                return
            for effect in self.effects:
                verb, _, target = effect.partition(" ")
                if verb.lower() == action.lower() and (not resource or not target or resource == target):
                    return
            self.reject(node, f"undeclared effect {action} {resource or ''}".rstrip())

        def resource(self, node):
            if isinstance(node, ast.Call) and node.args and ast.unparse(node.func) in ("Path", "pathlib.Path"):
                node = node.args[0]
            if isinstance(node, ast.Constant):
                return str(node.value)
            path = self.path(node)
            return None if path and path.startswith("@") else path

        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Load) and self.path(node) in self.moved:
                self.reject(node, f"use of {node.id} after ownership transfer")
            if isinstance(node.ctx, (ast.Store, ast.Del)) and node.id in tree.get("variables", {}):
                self.write(node, self.path(node))

        def visit_Attribute(self, node):
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                self.write(node, self.path(node))
            elif self.path(node) in self.moved:
                self.reject(node, f"use of {self.path(node)} after ownership transfer")
            self.generic_visit(node)

        visit_Subscript = visit_Attribute

        def visit_Assign(self, node):
            self.generic_visit(node)
            for lhs in node.targets:
                if isinstance(lhs, ast.Name) and lhs.id not in tree.get("variables", {}):
                    self.aliases[lhs.id] = self.path(node.value) or f"@{lhs.id}:{node.lineno}"

        def visit_AugAssign(self, node):
            self.write(node, self.path(node.target))
            self.generic_visit(node)

        def visit_Call(self, node):
            self.generic_visit(node)
            name = ast.unparse(node.func)
            if name in ("setattr", "delattr") and len(node.args) > 1:
                path = self.path(node.args[0])
                if path and isinstance(node.args[1], ast.Constant):
                    self.write(node, f"{path}.{node.args[1].value}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATORS:
                self.write(node, self.path(node.func.value))
            if name in ("print", "builtins.print", "sys.stdout.write", "sys.stderr.write"):
                self.effect(node, "Write", "output")
            elif name in ("input", "builtins.input", "sys.stdin.read", "sys.stdin.readline"):
                self.effect(node, "Read", "input")
            elif name == "open" or name.endswith(".open"):
                index = 1 if name in ("open", "builtins.open", "io.open") else 0
                if index:
                    source = node.args[0] if node.args else next(
                        (kw.value for kw in node.keywords if kw.arg == "file"), None)
                else:
                    source = node.func.value
                mode = next((kw.value for kw in node.keywords if kw.arg == "mode"),
                            node.args[index] if len(node.args) > index else ast.Constant(value="r"))
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
                    if set(mode.value) & set("wax+"):
                        self.effect(node, "Write", self.resource(source))
                    if set(mode.value) & set("r+"):
                        self.effect(node, "Read", self.resource(source))
            elif name.endswith((".write_text", ".write_bytes")):
                self.effect(node, "Write", self.resource(node.func.value))
            elif name.endswith((".read_text", ".read_bytes")):
                self.effect(node, "Read", self.resource(node.func.value))
            called = functions.get(name, {})
            if "ownership" not in called:
                return
            actual = dict(zip(called["inputs"], node.args))
            actual.update({kw.arg: kw.value for kw in node.keywords})
            for effect in called.get("effects", ()):
                action, _, target = effect.partition(" ")
                self.effect(node, action, self.resource(actual[target]) if target in actual else target)
            for key, arg in actual.items():
                path = self.path(arg)
                if not path:
                    continue
                mode = called["ownership"].get(key)
                if mode == "take":
                    if (self.granted is not None and path.partition(".")[0] in self.protected
                            and self.modes.get(path.partition(".")[0]) != "take"):
                        self.reject(node, f"cannot transfer borrowed input {path}")
                    self.moved.add(path)
                elif mode == "mutate":
                    for grant in _grants(called):
                        if grant.partition(".")[0] == key:
                            self.write(node, path + grant[len(key):])

        def visit_FunctionDef(self, node):
            # Nested definitions do not perform I/O until invoked.
            return

    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name in tree["functions"]:
            Access(node, functions[node.name])
        if isinstance(node, ast.ClassDef) and node.name in tree.get("classes", {}):
            methods = tree["classes"][node.name]["methods"]
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and method.name in methods:
                    Access(method, methods[method.name])
