"""Check direct native imports and declarations. Compilers still check native syntax and types."""

from pathlib import Path
import re

from promptc_api import public_members, public_names


# Keep words in comments and strings out of the name checks. Rust lifetimes are
# not quoted characters, and both languages have their own raw-string syntax.
_NON_CODE = re.compile(
    r'//[^\n]*|/\*.*?\*/'
    r'|R"(?P<delimiter>[^ ()\\\s]{0,16})\(.*?\)(?P=delimiter)"'
    r'|(?:br|r)(?P<hashes>\#*)".*?"(?P=hashes)'
    r'|"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\\n])'",
    re.DOTALL,
)


def _rust_uses(text):
    """Expand a use tree, including nested groups and aliases of self."""
    for statement in re.findall(r"\buse\s+([^;]+);", text):
        parents = []
        path = []
        for token in re.findall(r"\w+|[{},*]", statement) + [","]:
            if token == "{":
                parents.append(path)
                path = []
            elif token in (",", "}"):
                if path:
                    alias = None
                    if len(path) >= 3 and path[-2] == "as":
                        alias = path[-1]
                        path = path[:-2]
                    yield [part for prefix in parents for part in prefix] + path, alias
                path = []
                if token == "}" and parents:
                    parents.pop()
            else:
                path.append(token)


def _check_access(text, dependencies, rust, filename):
    public = {name: public_names(dep) for name, dep in dependencies.items()}
    aliases = {}
    if not rust and "stl" in dependencies:
        aliases["promptc"] = "stl"

    paths = []
    if rust:
        for module, alias in re.findall(r"\bextern\s+crate\s+(\w+)\s+as\s+(\w+)", text):
            aliases[alias] = module
        for path, alias in _rust_uses(text):
            path = [part for part in path if part not in ("crate", "self", "super")]
            if len(path) == 1 and alias and alias != "_":
                aliases[alias] = path[0]
            paths.append(path)
    else:
        for alias, name in re.findall(r"\bnamespace\s+(\w+)\s*=\s*(?:::)?(\w+)\s*;", text):
            aliases[alias] = name
        for name in re.findall(r"\busing\s+namespace\s+(?:::)?(\w+)\s*;", text):
            paths.append([name, "*"])

    # Resolve after collecting aliases. A Rust use item can occur after its first use.
    for chain in re.findall(r"\b\w+(?:\s*::\s*\w+)+", text):
        path = re.findall(r"\w+", chain)
        # Absolute paths may follow a keyword, e.g. return ::math::distance().
        while path and path[0] in ("self", "super", "crate", "return", "use", "using",
                                  "const", "typename", "new", "namespace"):
            path.pop(0)
        paths.append(path)

    for path in paths:
        if len(path) < 2:
            continue
        module, name = path[:2]
        visited = set()
        while module in aliases and module not in visited:
            visited.add(module)
            module = aliases[module]
        if module not in public:
            continue
        if "*" in path:
            raise ValueError(f"{filename}: import public names explicitly instead of {module}::*")
        members = public_members(dependencies[module], name)
        if rust and name in dependencies[module].get("classes", {}):
            members.update(("new", "default"))
        hidden = len(path) > 2 and members is not None and path[2] not in members
        if name not in public[module] or name.startswith("_") or "detail" in path[1:] or hidden:
            raise ValueError(f"{filename}: {'::'.join([module, *path[1:]])} is private or undeclared")


def _headers(text, rust):
    """Skip local bodies, including methods that share a free function's name."""
    depth = 0
    for header, end in re.findall(r"([^;{}]*)([;{}])", text + ";"):
        if depth:
            depth += (end == "{") - (end == "}")
            continue
        if end == "}":
            continue
        if end == "{":
            # A C++ library may wrap its declarations in a named namespace.
            namespace = re.search(r"\bnamespace\s+([\w:]+)\s*$", header)
            if not rust and namespace and "detail" not in namespace[1].split("::"):
                continue
            depth = 1
        yield header


def _check_library(text, tree, rust, filename):
    headers = list(_headers(text, rust))
    if rust:
        patterns = {
            "functions": r"\bpub\s+(?:(?:async|const|unsafe|extern)\s+)*fn\s+{name}\b",
            "classes": r"\bpub\s+(?:struct|type)\s+{name}\b",
            "traits": r"\bpub\s+(?:unsafe\s+)?trait\s+{name}\b",
            "variants": r"\bpub\s+(?:enum|type)\s+{name}\b",
            "variables": r"\bpub\s+static\s+(?:mut\s+)?{name}\s*:",
            "constants": r"\bpub\s+(?:const|static)\s+{name}\s*:",
        }
    else:
        patterns = {
            "functions": r"\b{name}\s*\(",
            "classes": r"\b(?:class|struct|using)\s+{name}\b|\btypedef\b.+\b{name}\s*$",
            "traits": r"\b(?:concept|class|struct)\s+{name}\b",
            "variants": r"\b(?:class|struct|enum|union|using)\s+{name}\b|\btypedef\b.+\b{name}\s*$",
            "variables": r"\b{name}\s*(?:=|$)",
            "constants": r"\b(?:const|constexpr|constinit)\b[^=;]*\b{name}\s*(?:=|$)",
        }
    for group, pattern in patterns.items():
        for name in tree.get(group, {}):
            if name in tree.get("exports", ()):
                continue  # A facade can re-export this type through a header or a pub use.
            required = re.compile(pattern.format(name=re.escape(name)), re.DOTALL)
            if not any(required.search(header) for header in headers):
                kind = "class" if group == "classes" else group[:-1]
                raise ValueError(f"{filename}: missing public {kind} {name}")


def check_native(code: bytes, tree: dict, dependencies: dict[str, dict],
                 target: str, filename: str, *, header: bytes | None = None) -> None:
    """Check access in both C++ files. Only the header can publish a split API."""
    rust = target == "Rust"
    text = _NON_CODE.sub(" ", code.decode("utf-8"))
    if rust:
        text = re.sub(r"\br#(?=\w)", "", text)
    if dependencies:
        _check_access(text, dependencies, rust, filename)
    if header is not None:
        if rust:
            raise ValueError(f"{filename}: separate headers are available only for C++")
        # The C++ process entry point belongs to the executable, not its public header.
        if tree.get("module") != "library" and "main" in tree.get("functions", {}):
            _check_library(text, {"functions": {"main": {}}}, False, filename)
            tree = {**tree, "functions": {k: v for k, v in tree["functions"].items() if k != "main"}}
        filename = str(Path(filename).with_suffix(".hpp"))
        text = _NON_CODE.sub(" ", header.decode("utf-8"))
        if dependencies:
            _check_access(text, dependencies, rust, filename)
    if header is not None or tree.get("module") == "library":
        _check_library(text, tree, rust, filename)
