"""Compile the example traces in the AST as ordinary, statically typed clients."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


TYPES = {
    "Rust": {"integer": "i64", "text": "String", "boolean": "bool"},
    "C++": {"integer": "std::int64_t", "text": "std::string", "boolean": "bool"},
}
CONTAINERS = {"LinkedList", "Stack", "Queue", "Deque", "BinarySearchTree"}
METHODS = {
    "push", "pop", "top", "push_front", "push_back", "pop_front", "pop_back",
    "front", "back", "enqueue", "dequeue", "insert", "remove", "get", "size", "items",
}


def scalar(kind, value, rust):
    """Only validated primitives and UTF-8 byte numbers enter the source."""
    if kind == "boolean" and type(value) is bool:
        return str(value).lower()
    if kind == "integer" and type(value) is int and -(2**63) <= value < 2**63:
        if rust:
            return f"{value}i64"
        return "INT64_MIN" if value == -(2**63) else f"std::int64_t{{{value}LL}}"
    if kind == "text" and isinstance(value, str):
        data = value.encode("utf-8")
        if rust:
            return f"String::from_utf8(vec!{list(data)}).unwrap()"
        return "std::string{" + ",".join(f"char({b})" for b in data) + "}"
    raise ValueError(f"Expected {kind}, received {value!r}")


def expectation(result, expected, bindings, language):
    rust = language == "Rust"
    types = TYPES[language]
    if result == "integer" and type(expected) is int and 0 <= expected < 2**63:
        return f"{expected}usize" if rust else f"std::size_t{{{expected}ULL}}"
    if result in ("Optional[Element]", "Optional[Value]"):
        kind = bindings[result[9:-1]]
        if expected is None:
            return "None" if rust else "std::nullopt"
        value = scalar(kind, expected, rust)
        return f"Some({value})" if rust else f"std::optional<{types[kind]}>{{{value}}}"
    if result == "List[Element]":
        kind = bindings["Element"]
        item_type = types[kind]
        items = [scalar(kind, value, rust) for value in expected]
    elif result == "List[Pair[Key, Value]]":
        key, value = bindings["Key"], bindings["Value"]
        args = f"{types[key]}, {types[value]}"
        item_type = f"({args})" if rust else f"std::pair<{args}>"
        items = []
        for k, v in expected:
            pair = f"{scalar(key, k, rust)}, {scalar(value, v, rust)}"
            items.append(f"({pair})" if rust else "{" + pair + "}")
    else:
        raise ValueError(f"Unsupported return type or example result for {result}")
    values = ", ".join(items)
    if rust:
        return f"Vec::<{item_type}>::from([{values}])"
    return f"std::vector<{item_type}>{{{values}}}"


def client(tree, language):
    rust = language == "Rust"
    lines = ["mod stl; use stl::*; fn main() {" if rust else
             '#include "stl.hpp"\n#include <cstdint>\n#include <string>\n#include <cassert>\n'
             'using namespace promptc; int main() {']
    count = 0
    for name, decl in tree["types"].items():
        for case in decl["examples"]:
            given = case["given"]
            literal, arguments = given["type"].split("[", 1)
            if name not in CONTAINERS or name != literal:
                raise ValueError(f"Unknown example type {literal}")
            kinds = [t.strip() for t in arguments.removesuffix("]").split(",")]
            bindings = dict(zip(decl["parameters"], kinds, strict=True))
            args = ", ".join(TYPES[language][k] for k in kinds)
            lines.append("{")
            lines.append(f"let mut c = {name}::<{args}>::new();" if rust else f"{name}<{args}> c;")
            for call, expected in zip(given["calls"], case["expect"]["results"], strict=True):
                method, *inputs = call
                if method not in METHODS:
                    raise ValueError(f"Unknown method {method}")
                spec = decl["methods"][method]
                values = [scalar(bindings[t], value, rust)
                          for t, value in zip(spec["inputs"].values(), inputs, strict=True)]
                if rust and method in ("get", "remove"):
                    values[0] = "&" + values[0]
                expr = f"c.{method}({', '.join(values)})"
                if spec["returns"] == "none":
                    if expected is not None:
                        raise ValueError(f"{method} has no return value")
                    lines.append(f"let _: () = {expr};" if rust else f"{expr};")
                else:
                    rhs = expectation(spec["returns"], expected, bindings, language)
                    lines.append(f"assert_eq!({expr}, {rhs});" if rust else f"assert(({expr} == {rhs}));")
            lines.append("}")
            count += 1
    return "\n".join(lines + ["}"]), count


def main(tree, executable, language):
    subprocess.run([str(executable)], check=True)
    source, count = client(tree, language)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        rust = language == "Rust"
        library = "stl.rs" if rust else "stl.hpp"
        shutil.copyfile(executable.parent / library, root / library)
        src = root / ("examples.rs" if rust else "examples.cpp")
        src.write_text(source, encoding="utf-8")
        binary = root / ("examples.exe" if os.name == "nt" else "examples")
        compiler = ([os.environ.get("RUSTC", "rustc"), "--edition=2021", "-Adead_code"] if rust
                    else [os.environ.get("CXX", "g++"), "-std=c++17"])
        subprocess.run([*compiler, str(src), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print(f"Passed {count} {language} collection examples.")


if __name__ == "__main__":
    main(json.load(sys.stdin), Path(sys.argv[1]).resolve(), sys.argv[2])
