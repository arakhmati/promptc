"""Generate a Python extension for the public declarations of a C++ prompt library."""

import ast
from importlib import metadata
import json
import keyword
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import sysconfig

from promptc_language import surface
from promptc_types import FIXED_SCALARS, NUMERIC


_SCALARS = {"integer": "std::int64_t", "real": "double", "boolean": "bool", "text": "std::string"}
_SCALARS.update(FIXED_SCALARS["C++"])
_TEMPLATES = {
    "List": ("std::vector", 1), "Tuple": ("std::vector", 1), "Pair": ("std::pair", 2),
    "Map": ("std::map", 2), "Optional": ("std::optional", 1), "Buffer": ("std::vector", 1),
}
_INSTALL = "Python bindings need pybind11. Install it with python -m pip install pybind11."


def version() -> str:
    try:
        return metadata.version("pybind11")
    except metadata.PackageNotFoundError as exc:
        raise ValueError(_INSTALL) from exc


def _identifier(name):
    if name.startswith("_"):
        raise ValueError(f"Public binding names cannot start with an underscore: {name}")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or keyword.iskeyword(name):
        raise ValueError(f"Invalid C++ binding identifier {name!r}")
    return name


_GROUPS = ("functions", "classes", "constants")


def parse_binding(text: str) -> dict:
    """Read an explicit allowlist. A missing group exports nothing in this binding."""
    lines = [(i, line.rstrip()) for i, line in enumerate(text.splitlines(), 1) if line.strip()]
    header = re.fullmatch(r"Binding (\w+):", lines[0][1]) if lines else None
    if not header:
        raise ValueError("Expected Binding module_name:")
    result = {"binding": _identifier(header[1])}
    seen = set()
    exported = set()
    group = None
    for number, line in lines[1:]:
        if group and line.startswith("    "):
            item = re.fullmatch(r"    (\w+)(?: as (\w+))?", line)
            if not item or (item[2] and group != "functions"):
                raise ValueError(f"Line {number}: expected a public name under {group.title()}")
            name = _identifier(item[1])
            alias = _identifier(item[2] or name)
            if name in result[group] or alias in exported:
                raise ValueError(f"Line {number}: duplicate binding for {name} as {alias}")
            result[group][name] = alias
            exported.add(alias)
            continue
        key, sep, value = line.partition(":")
        if not sep or key not in ("  Description", "  Arguments", "  Release GIL",
                                    "  Functions", "  Classes", "  Constants"):
            raise ValueError(f"Line {number}: unknown binding directive {line.strip()}")
        key = key.strip().lower().replace(" ", "_")
        if key in seen:
            raise ValueError(f"Line {number}: duplicate binding directive {key}")
        seen.add(key)
        value = value.strip()
        group = None
        if key in _GROUPS:
            if value:
                raise ValueError(f"Line {number}: list {key} on indented lines")
            group = key
            result[key] = {}
        elif key == "arguments":
            if value not in ("named", "positional"):
                raise ValueError(f"Line {number}: expected named or positional arguments")
            result[key] = value
        elif key == "description":
            if not value or not value.isprintable():
                raise ValueError(f"Line {number}: expected a description")
            result[key] = value
        else:
            names = [_identifier(s.strip()) for s in value.split(",")]
            if len(names) != len(set(names)):
                raise ValueError(f"Line {number}: duplicate name in Release GIL")
            result[key] = names
    for key in _GROUPS:
        if key in result and not result[key]:
            raise ValueError(f"Empty {key} in binding")
    if not exported:
        raise ValueError("List at least one public function, class or constant to bind")
    result.setdefault("arguments", "named")
    result.setdefault("release_gil", [])
    for name in result["release_gil"]:
        if name not in result.get("functions", {}):
            raise ValueError(f"Release GIL must name a selected source function: {name}")
    return result


def bound_interface(name: str, tree: dict, binding: dict) -> dict:
    """Return the Python-facing names for caller checks and extension examples."""
    if "visibility" in tree:
        tree = surface(tree)
    if binding["binding"] != name:
        raise ValueError(f"Expected Binding {name}, got {binding['binding']}")
    if tree.get("module") != "library":
        raise ValueError("Python bindings require Module: library")
    public = {"module": "library"}
    defaults = {}
    for group in _GROUPS:
        public[group] = {}
        for original, alias in binding.get(group, {}).items():
            if original not in tree.get(group, {}):
                raise ValueError(f"{name}.{original} is not among the declared public {group}")
            item = tree[group][original]
            if group == "functions" and binding["arguments"] == "positional":
                item = {**item, "positional_only": True}
            public[group][alias] = item
            if original in tree.get("defaults", {}):
                defaults[alias] = tree["defaults"][original]
    if defaults:
        public["defaults"] = defaults
    return public


def _cpp_type(text, records, where, dimensions=None):
    # Portable type applications have the same syntax as Python subscriptions.
    # Only names and whitelisted templates can contribute to generated C++.
    def translate(node):
        if isinstance(node, ast.Name):
            if dimensions and node.id in dimensions:
                raise ValueError
            if node.id in _SCALARS:
                return _SCALARS[node.id]
            if node.id in records:
                return records[node.id]
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            template, arity = _TEMPLATES.get(node.value.id, (None, 0))
            args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if node.value.id == "Tensor" and len(args) >= 2:
                if not isinstance(args[0], ast.Name) or args[0].id not in NUMERIC:
                    raise ValueError
                result = translate(args[0])
                for dim in args[1:]:
                    if isinstance(dim, ast.Name) and dimensions and dim.id in dimensions:
                        dimensions[dim.id] = True
                    elif not (isinstance(dim, ast.Constant) and type(dim.value) is int and dim.value > 0):
                        raise ValueError
                    result = f"std::vector<{result}>"
                return result
            if template and len(args) == arity:
                return f"{template}<{', '.join(map(translate, args))}>"
        raise ValueError

    try:
        return translate(ast.parse(text, mode="eval").body)
    except (SyntaxError, TypeError, ValueError) as exc:
        raise ValueError(f"Unsupported binding type {text!r} in {where}") from exc


def render(name: str, tree: dict, binding: dict | None = None) -> bytes:
    """Emit declared exports. A binding can select a subset and rename functions."""
    _identifier(name)
    if binding is not None:
        tree = bound_interface(name, tree, binding)
    elif "visibility" in tree:
        tree = surface(tree)
    if tree.get("module") != "library":
        raise ValueError("Python bindings require Module: library")
    for group, label in (("variables", "mutable variables"), ("variants", "variants"),
                         ("exports", "re-exports"), ("defaults", "default arguments or fields")):
        if tree.get(group):
            raise ValueError(f"Python bindings do not support {label}: {', '.join(tree[group])}")

    classes = tree.get("classes", {})
    for key, decl in classes.items():
        for field, label in (("parameters", "generic classes"), ("methods", "classes with methods"),
                             ("properties", "properties")):
            if decl.get(field):
                raise ValueError(f"Python bindings do not support {label}: {key}")
    records = {key: f"::{name}::{_identifier(key)}" for key in classes}
    options = binding or {}
    originals = {alias: source for source, alias in options.get("functions", {}).items()}

    def arguments(owner, params, dimensions=None):
        types, keywords = [], []
        for field, annotation in params.items():
            types.append(_cpp_type(annotation, records, f"{owner}.{field}", dimensions))
            keywords.append(f', pybind11::arg("{_identifier(field)}")')
        return types, "".join(keywords)

    lines = [
        "#include <pybind11/pybind11.h>", "#include <pybind11/stl.h>",
        "#include <cstdint>", "#include <map>", "#include <optional>",
        "#include <string>", "#include <utility>", "#include <vector>",
        f'#include "{name}.hpp"', "", f"PYBIND11_MODULE({name}, m) {{",
    ]
    if "description" in options:
        lines.append(f'    m.doc() = {json.dumps(options["description"], ensure_ascii=False)};')
    for key, cls in classes.items():
        fields = cls["fields"]
        record = records[key]
        types, keywords = arguments(key, fields)
        lines.append(f'    pybind11::class_<{record}>(m, "{key}")')
        lines.append(f"        .def(pybind11::init<{', '.join(types)}>(){keywords})")
        for field in fields:
            lines.append(f'        .def_readwrite("{field}", &{record}::{field})')
        lines[-1] += ";"

    for key, decl in tree.get("constants", {}).items():
        _identifier(key)
        kind = _cpp_type(decl["type"], records, key)
        lines.append(f'    m.attr("{key}") = static_cast<{kind}>(::{name}::{key});')

    for key, fn in tree.get("functions", {}).items():
        _identifier(key)
        # Dimensions describe the example shapes. The ABI carries one vector
        # per axis, so no C++ template instantiation depends on their values.
        dimensions = dict.fromkeys(fn.get("parameters", ()), False)
        if dimensions and "inputs" not in fn:
            raise ValueError(f"Unsupported generic function {key}")
        types, keywords = arguments(key, fn["inputs"], dimensions)
        original = _identifier(originals.get(key, key))
        if fn.get("positional_only"):
            keywords = ""
        if original in options.get("release_gil", []):
            keywords += ", pybind11::call_guard<pybind11::gil_scoped_release>()"
        params = ", ".join(f"{kind} a{i}" for i, kind in enumerate(types))
        args = ", ".join(f"a{i}" for i in range(len(types)))
        result = "void" if fn["returns"] == "none" else _cpp_type(fn["returns"], records, key, dimensions)
        if not all(dimensions.values()):
            raise ValueError(f"Unsupported generic function {key}: only tensor dimensions can be generic")
        lines.extend([f'    m.def("{key}", []({params}) -> {result} {{',
                      f"        return ::{name}::{original}({args});", f"    }}{keywords});"])
    return ("\n".join(lines) + "\n}\n").encode()


def compile_extension(source: Path, name: str, standard: str, implementation: Path | None = None,
                      *, native: dict | None = None) -> Path:
    """Compile beside the wrapper using the active interpreter's headers and ABI."""
    _identifier(name)
    if sys.platform not in ("linux", "darwin"):
        raise ValueError("Building Python bindings currently requires Linux or macOS")
    try:
        import pybind11
    except ImportError as exc:
        raise ValueError(_INSTALL) from exc

    includes = [sysconfig.get_path("include"), sysconfig.get_path("platinclude")]
    if not any((Path(path) / "Python.h").is_file() for path in includes):
        raise ValueError("Missing Python.h. Install development headers for the active Python.")
    output = source.with_name(name + sysconfig.get_config_var("EXT_SUFFIX"))
    headers = list(dict.fromkeys([pybind11.get_include(), *includes]))
    if native:
        from promptc_native_sources import build_commands, execute
        if implementation is None:
            raise ValueError(f"Missing C++ implementation for {name}")
        execute(build_commands(native, source.parent, [source, implementation], output,
                               standard=standard, includes=headers, shared=True))
        return output
    cmd = shlex.split(os.environ.get("CXX", "c++"))
    cmd += [f"-std={standard}", "-shared", "-fPIC", "-fvisibility=hidden", "-O2"]
    if sys.platform == "darwin":
        cmd += ["-undefined", "dynamic_lookup"]
    cmd.extend(f"-I{path}" for path in headers)
    cmd.append(str(source))
    if implementation is not None:
        cmd.append(str(implementation))
    subprocess.run([*cmd, "-o", str(output)], check=True, timeout=120, stderr=subprocess.PIPE)
    return output
