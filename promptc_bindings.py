"""Generate a Python extension for the public declarations of a C++ prompt library."""

import ast
from importlib import metadata
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import sysconfig


_SCALARS = {"integer": "std::int64_t", "real": "double", "boolean": "bool", "text": "std::string"}
_TEMPLATES = {
    "List": ("std::vector", 1), "Tuple": ("std::vector", 1), "Pair": ("std::pair", 2),
    "Map": ("std::map", 2), "Optional": ("std::optional", 1),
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
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
        raise ValueError(f"Invalid C++ binding identifier {name!r}")
    return name


def _cpp_type(text, records, where):
    # Portable type applications have the same syntax as Python subscriptions.
    # Only names and whitelisted templates can contribute to generated C++.
    def translate(node):
        if isinstance(node, ast.Name):
            if node.id in _SCALARS:
                return _SCALARS[node.id]
            if node.id in records:
                return records[node.id]
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            template, arity = _TEMPLATES.get(node.value.id, (None, 0))
            args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if template and len(args) == arity:
                return f"{template}<{', '.join(map(translate, args))}>"
        raise ValueError

    try:
        return translate(ast.parse(text, mode="eval").body)
    except (SyntaxError, TypeError, ValueError) as exc:
        raise ValueError(f"Unsupported binding type {text!r} in {where}") from exc


def render(name: str, tree: dict) -> bytes:
    """Emit only declared library exports. Never inspect or expose header helpers."""
    _identifier(name)
    if tree.get("module") != "library":
        raise ValueError("Python bindings require Module: library")
    for group, label in (("variables", "mutable variables"), ("types", "classes"),
                         ("struct_parameters", "generic structs"), ("properties", "properties"),
                         ("exports", "re-exports"), ("defaults", "default arguments or fields")):
        if tree.get(group):
            raise ValueError(f"Python bindings do not support {label}: {', '.join(tree[group])}")

    structs = tree.get("structs", {})
    records = {key: f"::{name}::{_identifier(key)}" for key in structs}

    def arguments(owner, params):
        types, keywords = [], []
        for field, annotation in params.items():
            types.append(_cpp_type(annotation, records, f"{owner}.{field}"))
            keywords.append(f', pybind11::arg("{_identifier(field)}")')
        return types, "".join(keywords)

    lines = [
        "#include <pybind11/pybind11.h>", "#include <pybind11/stl.h>",
        "#include <cstdint>", "#include <map>", "#include <optional>",
        "#include <string>", "#include <utility>", "#include <vector>",
        f'#include "{name}.hpp"', "", f"PYBIND11_MODULE({name}, m) {{",
    ]
    for key, fields in structs.items():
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
        if fn.get("parameters"):
            raise ValueError(f"Python bindings do not support generic function {key}")
        types, keywords = arguments(key, fn["inputs"])
        params = ", ".join(f"{kind} a{i}" for i, kind in enumerate(types))
        args = ", ".join(f"a{i}" for i in range(len(types)))
        result = "void" if fn["returns"] == "none" else _cpp_type(fn["returns"], records, key)
        lines.extend([f'    m.def("{key}", []({params}) -> {result} {{',
                      f"        return ::{name}::{key}({args});", f"    }}{keywords});"])
    return ("\n".join(lines) + "\n}\n").encode()


def compile_extension(source: Path, name: str, standard: str) -> Path:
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
    cmd = shlex.split(os.environ.get("CXX", "c++"))
    cmd += [f"-std={standard}", "-shared", "-fPIC", "-fvisibility=hidden", "-O2"]
    if sys.platform == "darwin":
        cmd += ["-undefined", "dynamic_lookup"]
    cmd.extend(f"-I{path}" for path in dict.fromkeys([pybind11.get_include(), *includes]))
    subprocess.run([*cmd, str(source), "-o", str(output)], check=True, timeout=120)
    return output
