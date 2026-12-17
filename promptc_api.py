"""Names that a prompt module can import are determined by the source declarations."""
import ast


TYPE_GROUPS = ("classes", "variants", "traits")
GROUPS = (*TYPE_GROUPS, "functions", "constants", "variables")


def public_names(tree):
    return set(tree.get("exports", [])) | {name for group in GROUPS for name in tree.get(group, {})}


def public_members(tree, name):
    """Return the declared members of a class, trait or variant."""
    if name in tree.get("classes", {}):
        cls = tree["classes"][name]
        return {key for group in ("fields", "properties", "methods") for key in cls.get(group, {})}
    if name in tree.get("variants", {}):
        return set(tree["variants"][name]["cases"])
    if name in tree.get("traits", {}):
        return set(tree["traits"][name]["methods"])
    return None


def interface(tree, deps):
    """Expand only explicitly re-exported types for a downstream type check."""
    result = dict(tree)
    for name in tree.get("exports", []):
        providers = [(other, group) for other in deps.values() for group in TYPE_GROUPS
                     if name in other.get(group, {})]
        if len(providers) != 1 or any(name in tree.get(group, {}) for group in GROUPS):
            raise ValueError(f"Expected exactly one imported type for export {name}")
        dep, group = providers[0]
        if dep.get("visibility", {}).get(name) in ("internal", "private"):
            raise ValueError(f"Only public types can be re-exported: {name}")
        for key in (group, "defaults"):
            if name in dep.get(key, {}):
                result[key] = {**result.get(key, {}), name: dep[key][name]}
    return result


def python_public_module(code, tree):
    """Keep helpers usable by the module's own functions but out of ordinary imports."""
    names = sorted(public_names(tree))
    writable = sorted(tree.get("variables", {}))
    guard = f'''
# promptc public module surface. Module globals remain available internally.
__all__ = {names!r}
def _promptc_publish():
    import sys
    from types import ModuleType
    class PublicModule(ModuleType):
        def __getattribute__(self, key):
            if key not in {names!r} and not key.startswith("__"):
                raise AttributeError(f"{{key}} is private to {{__name__}}")
            return super().__getattribute__(key)
        def __setattr__(self, key, value):
            if key not in {writable!r} and not key.startswith("__"):
                raise AttributeError(f"{{key}} is not a writable public variable")
            super().__setattr__(key, value)
        def __delattr__(self, key):
            raise AttributeError("Cannot remove a module declaration")
        def __dir__(self):
            return list(__all__)
    sys.modules[__name__].__class__ = PublicModule
_promptc_publish()
'''
    return code + guard.encode()


def check_python_api(module, tree, deps, filename):
    """Check normal Python imports, qualified uses and statically known receivers."""
    def reject(node, message):
        raise ValueError(f"{filename}:{node.lineno}: {message}")

    # Reject direct contradictions of a public scalar type. Dynamic expressions,
    # unannotated parameters and target-specific container views are left alone.
    scalars = {"int": "integer", "float": "real", "str": "text", "bool": "boolean", "None": "none"}

    def check_scalar(expr, expected, where, annotation=False):
        if expr is None or expected not in scalars.values():
            return
        actual = None
        if annotation:
            actual = scalars.get(ast.unparse(expr))
        elif isinstance(expr, ast.Constant):
            actual = "none" if expr.value is None else scalars.get(type(expr.value).__name__)
        if actual and actual != expected and (expected, actual) != ("real", "integer"):
            reject(expr, f"{where}: expected {expected}, got {actual}")

    def check_signature(func, spec):
        for arg, expected in zip(func.args.args[-len(spec["inputs"]):], spec["inputs"].values()):
            check_scalar(arg.annotation, expected, f"{func.name}.{arg.arg}", True)
        check_scalar(func.returns, spec["returns"], f"{func.name} return", True)
        for stmt in func.body:
            if isinstance(stmt, ast.Return):
                check_scalar(stmt.value, spec["returns"], f"{func.name} return")

    def targets(node):
        if isinstance(node, ast.Assign):
            return node.targets
        if isinstance(node, ast.AnnAssign):
            return [node.target]
        return []

    def check_class(node, info):
        properties = info.get("properties", {})
        expected = {**info.get("fields", {}), **properties}
        provided = set()

        def field(name, stmt):
            if name in expected:
                provided.add(name)
                check_scalar(getattr(stmt, "annotation", None), expected[name], f"{node.name}.{name}", True)
                check_scalar(stmt.value, expected[name], f"{node.name}.{name}")

        for part in node.body:
            for target in targets(part):
                if isinstance(target, ast.Name):
                    field(target.id, part)
            if not isinstance(part, ast.FunctionDef):
                continue
            if part.name in info.get("methods", {}):
                check_signature(part, info["methods"][part.name])
            if part.name in properties and any(
                isinstance(d, ast.Name) and d.id == "property" for d in part.decorator_list
            ):
                provided.add(part.name)
                check_scalar(part.returns, properties[part.name], f"{node.name}.{part.name}", True)
            if part.name == "__init__" and part.args.args:
                receiver = part.args.args[0].arg
                for stmt in part.body:
                    for target in targets(stmt):
                        if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                                and target.value.id == receiver):
                            field(target.attr, stmt)
        missing = expected.keys() - provided
        if missing:
            reject(node, f"Missing public members of {node.name}: {sorted(missing)}")

    # A variant can be a class, a typed mapping or a named union alias. Its
    # representation is private. Only the name and its tagged values are public.
    traits = set(tree.get("traits", {}))
    variants = set(tree.get("variants", {}))
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name in tree.get("functions", {}):
            check_signature(node, tree["functions"][node.name])
        if isinstance(node, ast.ClassDef):
            variants.discard(node.name)
            if node.name in traits:
                traits.remove(node.name)
                methods = {item.name: item for item in node.body if isinstance(item, ast.FunctionDef)}
                for key, signature in tree["traits"][node.name]["methods"].items():
                    method = methods.get(key)
                    if not method or len(method.args.args) != len(signature["inputs"]) + 1:
                        reject(node, f"Missing or incorrect trait method {node.name}.{key}")
                    check_signature(method, signature)
            if node.name in tree.get("classes", {}):
                check_class(node, tree["classes"][node.name])
        elif hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            variants.discard(node.name.id)
        elif variants and getattr(node, "value", None) is not None:
            variants.difference_update(t.id for t in targets(node) if isinstance(t, ast.Name))
    if variants:
        raise ValueError(f"{filename}: missing public variant(s) {', '.join(sorted(variants))}")
    if traits:
        raise ValueError(f"{filename}: missing trait(s) {', '.join(sorted(traits))}")

    declared = {**tree.get("constants", {}), **tree.get("variables", {})}
    values = {}
    for item in module.body:
        for target in targets(item):
            if not isinstance(target, ast.Name) or target.id not in declared:
                continue
            name = target.id
            if name in values and name in tree.get("constants", {}):
                reject(item, f"Reassigned constant {name}")
            values[name] = item.value
            spec = declared[name]
            check_scalar(item.value, spec["type"], name)
            if isinstance(item, ast.AnnAssign):
                check_scalar(item.annotation, spec["type"], name, True)
            if "value" in spec:
                try:
                    literal = ast.literal_eval(item.value)
                except (ValueError, TypeError):
                    reject(item, f"Expected the declared initial value of {name}")
                if type(literal) is not type(spec["value"]) or literal != spec["value"]:
                    reject(item, f"Wrong initial value of {name}")
    missing = declared.keys() - values.keys()
    if missing:
        raise ValueError(f"{filename}: missing declared value(s) {', '.join(sorted(missing))}")

    if not deps:
        return

    aliases, symbols = {}, {}

    def require(node, dep, key):
        if key not in public_names(deps[dep]):
            reject(node, f"{dep}.{key} is private or undeclared")
        if isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)) and key not in deps[dep].get("variables", {}):
            reject(node, f"{dep}.{key} is not a writable public variable")

    class Check(ast.NodeVisitor):
        def visit_Import(self, node):
            for item in node.names:
                if item.name in deps:
                    aliases[item.asname or item.name] = item.name
                elif item.name.startswith("_stl") and "stl" in deps:
                    reject(node, "Use the public stl interface")

        def visit_ImportFrom(self, node):
            if node.module in deps:
                for item in node.names:
                    require(node, node.module, item.name)
                    symbols[item.asname or item.name] = node.module, item.name
            elif (node.module or "").startswith("_stl") and "stl" in deps:
                reject(node, "Use the public stl interface")

        def origin(self, expr):
            if isinstance(expr, ast.Name):
                return symbols.get(expr.id)
            if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name) and expr.value.id in aliases:
                return aliases[expr.value.id], expr.attr
            if isinstance(expr, ast.Attribute) and (ref := self.origin(expr.value)):
                dep, name = ref
                cls = deps[dep].get("classes", {}).get(name, {})
                result = cls.get("fields", {}).get(expr.attr) or cls.get("properties", {}).get(expr.attr)
                if result:
                    return dep, result.split("[")[0]
            if isinstance(expr, ast.Subscript):
                return self.origin(expr.value)
            if isinstance(expr, ast.Call):
                ref = self.origin(expr.func)
                if ref:
                    dep, key = ref
                    result = deps[dep].get("functions", {}).get(key, {}).get("returns", key)
                    return dep, result.split("[")[0]

        def visit_FunctionDef(self, node):
            outer = aliases.copy(), symbols.copy()
            for arg in node.args.args:
                aliases.pop(arg.arg, None)
                symbols.pop(arg.arg, None)
                if ref := self.origin(arg.annotation):
                    symbols[arg.arg] = ref
            self.generic_visit(node)
            aliases.clear()
            aliases.update(outer[0])
            symbols.clear()
            symbols.update(outer[1])

        def visit_Assign(self, node):
            self.generic_visit(node)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    if isinstance(node.value, ast.Name) and node.value.id in aliases:
                        aliases[target.id] = aliases[node.value.id]
                    elif ref := self.origin(node.value):
                        symbols[target.id] = ref
                    else:
                        aliases.pop(target.id, None)
                        symbols.pop(target.id, None)

        def visit_AnnAssign(self, node):
            self.generic_visit(node)
            ref = self.origin(node.value) or self.origin(node.annotation)
            if ref and isinstance(node.target, ast.Name):
                symbols[node.target.id] = ref

        def visit_Attribute(self, node):
            if isinstance(node.value, ast.Name) and node.value.id in aliases:
                require(node, aliases[node.value.id], node.attr)
            elif ref := self.origin(node.value):
                dep, name = ref
                spec = deps[dep]
                members = public_members(spec, name)
                if members is not None and node.attr not in members:
                    reject(node, f"{dep}.{name}.{node.attr} is private or undeclared")
                if (members is not None and isinstance(node.ctx, (ast.Store, ast.Del))
                        and node.attr not in spec.get("classes", {}).get(name, {}).get("fields", {})):
                    reject(node, f"{dep}.{name}.{node.attr} is not a writable public field")
            self.generic_visit(node)

        def visit_Call(self, node):
            if (isinstance(node.func, ast.Name) and node.func.id in ("getattr", "setattr", "delattr")
                    and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                    and isinstance(node.args[1].value, str)):
                ctx = {"getattr": ast.Load, "setattr": ast.Store, "delattr": ast.Del}[node.func.id]
                ref = ast.Attribute(value=node.args[0], attr=node.args[1].value, ctx=ctx())
                self.visit_Attribute(ast.copy_location(ref, node))
            if ref := self.origin(node.func):
                dep, name = ref
                signature = deps[dep].get("functions", {}).get(name)
                if signature:
                    if signature.get("positional_only") and node.keywords:
                        reject(node, f"{dep}.{name} takes positional arguments only")
                    for key, expr in zip(signature["inputs"], node.args):
                        check_scalar(expr, signature["inputs"][key], f"{dep}.{name}.{key}")
                    for kw in node.keywords:
                        if kw.arg in signature["inputs"]:
                            check_scalar(kw.value, signature["inputs"][kw.arg], f"{dep}.{name}.{kw.arg}")
            self.generic_visit(node)

    Check().visit(module)
