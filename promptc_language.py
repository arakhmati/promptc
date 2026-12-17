"""Resolve import surfaces and implementation guidance without changing portable ASTs."""
from copy import deepcopy
import hashlib
import json
import re

from promptc_api import GROUPS, public_names


def import_line(text):
    """An optional qualifier addresses a sibling in a declared logical package."""
    match = re.fullmatch(r"((?:[a-zA-Z_]\w*\.)*)([a-zA-Z_]\w*)(?: as ([a-zA-Z_]\w*))?(?:: (.+))?", text)
    if not match:
        raise ValueError(f"Expected a package, module, optional alias and optional members in {text}")
    package, name, alias, items = match.groups()
    selected = [s.strip() for s in items.split(",")] if items else []
    if len(set(selected)) != len(selected) or any(not re.fullmatch(r"[a-zA-Z_]\w*", s) for s in selected):
        raise ValueError(f"Invalid import list for {name}")
    return name, {"package": package.rstrip("."), "alias": alias or name, "members": selected}


def surface(tree, caller=None, name=None):
    """Filter declarations before type checking, generating code or checking access."""
    rule = (caller or {}).get("imports", {}).get(name, {})
    package = tree.get("package")
    if rule.get("package") and rule["package"] != package:
        raise ValueError(f"{name} does not belong to package {rule['package']}")
    same = package and package == (caller or {}).get("package")
    visibility = tree.get("visibility", {})
    allowed = {n for n in public_names(tree)
               if visibility.get(n, "public") in (("public", "internal") if same else ("public",))}
    if rule.get("members"):
        missing = set(rule["members"]) - allowed
        if missing:
            raise ValueError(f"{name}: private or unknown import {sorted(missing)}")
        allowed = set(rule["members"])
    if not visibility and not rule:
        return tree
    result = dict(tree)
    for group in (*GROUPS, "defaults", "notes", "visibility"):
        if group in tree:
            result[group] = {k: v for k, v in tree[group].items() if k in allowed}
    if "exports" in tree:
        result["exports"] = [item for item in tree["exports"] if item in allowed]
    result.pop("type_refs", None)
    return result


def imports_for(tree, dependencies, aliases=False):
    result = {}
    for name, dep in dependencies.items():
        key = tree.get("imports", {}).get(name, {}).get("alias", name) if aliases else name
        if key in result:
            raise ValueError(f"Duplicate import alias {key}")
        result[key] = surface(dep, tree, name)
    return result


def parse_strategy(text):
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if len(lines) < 3 or not re.fullmatch(r"Implementation: \w+", lines[0]) or not re.fullmatch(r"Target: \w+", lines[1]):
        raise ValueError("Expected Implementation and Target")
    result = {"implementation": lines[0].split()[1], "target": lines[1].split()[1], "functions": {}}
    i = 2
    if lines[i].startswith("Architecture: "):
        result["architecture"] = lines[i].split(": ", 1)[1]
        i += 1
    while i < len(lines):
        match = re.fullmatch(r"Function (\w+):", lines[i])
        if not match or match[1] in result["functions"]:
            raise ValueError(f"Expected a distinct function at {lines[i]}")
        fn = result["functions"][match[1]] = {}
        i += 1
        while i < len(lines) and lines[i].startswith("  "):
            section = re.fullmatch(r"  (Strategy|Configuration|Optimization):", lines[i])
            if not section or section[1].lower() in fn:
                raise ValueError(f"Invalid implementation section {lines[i]}")
            key = section[1].lower()
            i += 1
            values = []
            while i < len(lines) and lines[i].startswith("    "):
                values.append(lines[i][4:])
                i += 1
            if not values:
                raise ValueError(f"Empty {key}")
            if key == "configuration":
                fn[key] = {}
                for line in values:
                    field, sep, value = line.partition(": ")
                    if not field.isidentifier() or not sep or field in fn[key]:
                        raise ValueError(f"Invalid configuration setting {line}")
                    fn[key][field] = json.loads(value)
            else:
                fn[key] = "\n".join(values)
        if not fn:
            raise ValueError("Expected implementation guidance")
    if not result["functions"]:
        raise ValueError("No functions in implementation")
    return result


def layer_paths(path, slug, arch):
    yield path.with_suffix(f".{slug}.prompt")
    if arch:
        yield path.with_suffix(f".{slug}.{arch}.prompt")


def strategy(path, tree, slug, options):
    functions, hashes = {}, {}
    for file in layer_paths(path, slug, options.get("arch")):
        if not file.is_file():
            continue
        data = file.read_bytes()
        layer = parse_strategy(data.decode())
        validate_strategy(file, layer, tree)
        hashes[file.name] = hashlib.sha256(data).hexdigest()
        for name, settings in layer["functions"].items():
            current = functions.setdefault(name, {})
            for key, value in settings.items():
                if key == "configuration":
                    current.setdefault(key, {}).update(value)
                else:
                    current[key] = value
    return functions, hashes


def validate_strategy(path, layer, tree):
    tags = [layer["implementation"], layer["target"]]
    if layer.get("architecture"):
        tags.append(layer["architecture"])
    if path.name != ".".join([*tags, "prompt"]):
        raise ValueError(f"Implementation target or architecture mismatches {path}")
    for name in layer["functions"]:
        if name not in tree["functions"]:
            raise ValueError(f"Unknown function {name} in {path}")


def contract_parts(tree):
    """A changed example or complexity note does not change the public ABI."""
    api = deepcopy(tree)
    examples, behavior = {}, {}
    for group in ("classes", "functions"):
        for name, decl in api.get(group, {}).items():
            examples[name] = decl.pop("examples", [])
            behavior[name] = decl.pop("behavior", "")
            decl.pop("complexity", None)
    for field in ("notes", "type_refs"):
        api.pop(field, None)
    return api, behavior, examples
