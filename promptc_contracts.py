"""Application contracts and ordered, workspace-local prompt composition."""
import json
import math
from pathlib import Path
import re

NAME = r"[A-Za-z_][A-Za-z_0-9]*"
FIELD = NAME + rf"(?:\.(?:{NAME}|[0-9]+))*"
METRICS = {"mean_ms", "max_ms", "p95_ms", "total_ms"}


def number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def read_json(value):
    def unique(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key {key}")
            result[key] = item
        return result

    def finite(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("Expected finite JSON numbers")
        return value

    try:
        return json.loads(value, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)
    except RecursionError as exc:
        raise ValueError("JSON is nested too deeply") from exc


def import_path(value):
    if (not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*\.prompt", value)
            or set(value.split("/")) & {".", ".."}):
        raise ValueError(f"Unsafe prompt import {value!r}")
    return value


def _pair(lines, pos, *, descriptive=False):
    """Read one Given/Expect pair. Preserve the original prose example syntax."""
    def error(message):
        return ValueError(f"Line {lines[min(pos, len(lines) - 1)][0]}: {message}")

    def peek():
        return lines[pos][1] if pos < len(lines) else ""

    def fields(header, pattern):
        nonlocal pos
        if peek() != "    " + header + ":":
            raise error(f"Expected {header}")
        pos += 1
        result = {}
        while peek().startswith("      "):
            match = re.fullmatch(rf"      ({pattern}): +(.+)", peek())
            if not match:
                raise error("Expected an indented JSON field")
            key, raw = match.groups()
            if key in result:
                raise error(f"Duplicate field {key}")
            try:
                result[key] = json.loads(raw) if descriptive else read_json(raw)
            except ValueError as exc:
                if descriptive:
                    raise error(f"Example value for {key} must be JSON ({exc})") from exc
                raise error(str(exc)) from exc
            pos += 1
        if not result and not (descriptive and header == "Given"):
            raise error(f"Empty {header}")
        return result

    given = fields("Given", r"[A-Za-z_]\w*" if descriptive else NAME)
    expect = fields("Expect", r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*" if descriptive else FIELD)
    return given, expect, pos


def parse_file(lines, role, path):
    """Read an ordinary mirror or reusable section, without opening imports."""
    from promptc_formulas import variables

    pos = 1
    section = role == "Section"
    item = {"kind": role.lower(), "name" if section else "source": path}

    def peek():
        return lines[pos][1] if pos < len(lines) else ""

    def error(reason):
        line = lines[pos][0] if pos < len(lines) else lines[-1][0] + 1
        return ValueError(f"Line {line}: {reason}")

    def paragraph():
        nonlocal pos
        pos += 1
        body = []
        while peek().startswith("    "):
            if body and lines[pos][0] > lines[pos - 1][0] + 1:
                body.append("")
            body.append(peek()[4:])
            pos += 1
        if not body:
            raise error(f"Missing description in {path}")
        return "\n".join(body)

    def examples(descriptive):
        nonlocal pos
        pos += 1
        pairs = []
        while peek() == "    Given:":
            given, expect, pos = _pair(lines, pos, descriptive=descriptive)
            pairs.append({"given": given, "expect": expect})
        if not pairs:
            raise error(f"Missing Given and Expect in {path}")
        return pairs

    while peek().startswith("  Import: "):
        name = peek()[10:]
        if name.startswith("workspace:specs/"):
            import_path(name.removeprefix("workspace:"))
        else:
            import_path(name)
        item.setdefault("imports", []).append(name)
        pos += 1
    while match := re.fullmatch(rf"  (Type|Formula|Invariant|Requirement|Constraint): ({NAME})", peek()):
        kind, name = match.groups()
        body = paragraph()
        if kind == "Formula":
            if not body.startswith("Expression: ") or "\n" in body:
                raise error(f"Expected one Expression for {name}")
            body = body.removeprefix("Expression: ")
            variables(body)
        item.setdefault("definitions", []).append(dict(kind=kind.lower(), name=name, text=body))

    item["behavior"] = paragraph() if peek() == "  Behavior:" else ""
    item["examples"] = examples(True) if peek() == "  Examples:" else []
    while match := re.fullmatch(rf"  Run: ({NAME})", peek()):
        item.setdefault("runs", []).append(dict(name=match[1], examples=examples(False)))
    if peek():
        raise error(f"Unexpected file declaration in {path}: {peek().strip()}")
    if not section and (not item["behavior"] or not (item["examples"] or item.get("runs"))):
        raise error("Expected Behavior followed by Examples or Run")
    if section and not (item.get("definitions") or item.get("runs") or item["examples"]):
        raise error(f"Empty section {path}")
    return item


def parse_contract(lines):
    """Parse one file, deferring references to the resolved import graph."""
    from promptc_formulas import variables
    pos = 0

    def error(message):
        return ValueError(f"Line {lines[min(pos, len(lines)-1)][0]}: {message}")

    def peek():
        return lines[pos][1] if pos < len(lines) else ""

    def take(prefix):
        nonlocal pos
        if not peek().startswith(prefix) or len(peek()) == len(prefix):
            raise error(f"Expected {prefix.strip()}")
        value = peek()[len(prefix):]
        pos += 1
        return value

    def recipe():
        nonlocal pos
        pos += 1
        build = {"files": [], "outputs": {}}
        while peek().startswith("    "):
            if peek().startswith("    File: "):
                build["files"].append(take("    File: "))
            elif peek().startswith("    Output: "):
                path, _, digest = take("    Output: ").rpartition(" ")
                if path in build["outputs"]:
                    raise error(f"Duplicate output {path}")
                build["outputs"][path] = digest
            elif peek().startswith("    Command: ") and "command" not in build:
                build["command"] = read_json(take("    Command: "))
            else:
                raise error("Expected File, Output or a single Command")
        return build

    name = take("Contract: ")
    if not re.fullmatch(NAME, name):
        raise error("Invalid contract name")
    result = {"kind": "contract", "name": name, "imports": [], "cases": []}
    while peek():
        if peek().startswith("  Import: "):
            result["imports"].append(import_path(take("  Import: ")))
        elif peek().startswith("  Adapter: ") and "adapter" not in result:
            argv = read_json(take("  Adapter: "))
            if not (isinstance(argv, list) and argv and
                    all(isinstance(s, str) and s.strip() and "\0" not in s for s in argv)):
                raise error("Expected a nonempty adapter argument array")
            result["adapter"] = argv
        elif peek() == "  Rebuild:" and "rebuild" not in result:
            result["rebuild"] = recipe()
        else:
            match = re.fullmatch(rf"  (Scenario|Formula|Performance): ({NAME})", peek())
            if not match:
                raise error("Unknown or repeated contract declaration")
            pos += 1
            kind, label = match.groups()
            case = {"kind": kind.lower(), "name": label, "examples": []}
            if peek() == "    Behavior:":
                pos += 1
                body = []
                while peek().startswith("      "):
                    body.append(peek()[6:])
                    pos += 1
                if not body:
                    raise error(f"Missing behavior for {label}")
                case["behavior"] = "\n".join(body)
            if kind == "Formula":
                case["expression"] = take("    Expression: ")
                args = variables(case["expression"])
            while peek() == "    Given:":
                given, expect, pos = _pair(lines, pos)
                if kind == "Formula":
                    if given.keys() != args or not all(map(number, given.values())):
                        raise error(f"{label} requires numeric inputs {sorted(args)}")
                    if set(expect) != {"result"} or not number(expect["result"]):
                        raise error(f"{label} requires one numeric result")
                if kind == "Performance":
                    keys = METRICS & expect.keys()
                    if not keys or any(not number(expect[k]) or expect[k] < 0 for k in keys):
                        raise error("Expected a nonnegative performance budget")
                case["examples"].append({"given": given, "expect": expect})
            if not case["examples"]:
                raise error(f"Missing Given/Expect for {label}")
            result["cases"].append(case)
    if not (result["imports"] or result["cases"] or "rebuild" in result):
        raise error("Empty contract")
    return result


def workspace(path):
    return next((p for p in path.parents if (p / "promptc.toml").is_file()), path.parent)


def _walk(root, path, tree):
    """Preorder linearization. Never let a diamond execute a case twice."""
    from promptc import parse
    stack, done = [], set()
    kind = "contract" if tree["kind"] == "contract" else "section"

    def visit(file, item):
        relative = file.relative_to(root)
        if file in stack:
            raise ValueError(f"Import cycle at {relative}")
        if file in done:
            return
        if len(stack) >= 64:
            raise ValueError(f"Too many nested imports at {relative}")
        stack.append(file)
        yield relative.as_posix(), item
        for name in item.get("imports", []):
            if kind == "section" and name.startswith("workspace:specs/"):
                child = root / import_path(name.removeprefix("workspace:"))
            else:
                child = file.parent / import_path(name)
            if (not child.is_relative_to(root) or
                    any(parent.is_symlink() for parent in (child, *child.parents) if parent.is_relative_to(root))
                    or not child.is_file()):
                raise ValueError(f"{relative}: missing or unsafe import {name}")
            if child in stack:
                raise ValueError(f"Import cycle from {relative} to {name}")
            if child in done:
                continue
            try:
                sub = parse(child.read_text(encoding="utf-8"))
            except ValueError as exc:
                raise ValueError(f"{child}: {exc}") from exc
            if sub.get("kind") != kind or (kind == "section" and not name.endswith(".section.prompt")):
                raise ValueError(f"{relative}: expected a {kind} import at {name}")
            yield from visit(child, sub)
        stack.pop()
        done.add(file)

    yield from visit(path, tree)


def _numeric_shape(value):
    if number(value):
        return ()
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a number or a nonempty numeric array")
    shapes = {_numeric_shape(item) for item in value}
    if len(shapes) != 1:
        raise ValueError("Expected a rectangular numeric array")
    return (len(value), *shapes.pop())


def resolve(root, path, tree=None, *, example_origins=False):
    """Return the effective contract or a file specification with sections expanded."""
    from promptc import parse
    root, path = Path(root).resolve(), Path(path).absolute()
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError(f"Unsafe prompt path {path}")
    if tree is None:
        tree = parse(path.read_text(encoding="utf-8"))
    if tree.get("kind") != "contract" and (
            "functions" in tree or not any(tree.get(k) for k in ("imports", "definitions", "runs"))):
        return tree
    entries = list(_walk(root, path, tree))
    resolved = dict(tree, dependencies=[p for p, _ in entries[1:]])
    if tree["kind"] != "contract":
        if example_origins:
            resolved["example_origins"] = [
                (origin, index) for origin, part in entries
                for index in range(1, len(part["examples"]) + 1)
            ]
        return _expand_sections(resolved, entries)

    from promptc_formulas import variables
    from promptc_reconstruct import validate
    resolved["cases"] = []
    names, formulas = {}, {}
    settings = {}
    for origin, part in entries:
        for key in ("adapter", "rebuild"):
            if key in part:
                if key in settings:
                    raise ValueError(f"{origin}: duplicate {key} from {settings[key]}")
                settings[key] = origin
                resolved[key] = part[key]
        for case in part["cases"]:
            label = case["name"]
            if label in names:
                raise ValueError(f"{origin}: duplicate {label} from {names[label]}")
            names[label] = origin
            resolved["cases"].append(dict(case, source=origin))
            if case["kind"] == "formula":
                formulas[label] = variables(case["expression"])
    if "rebuild" in resolved:
        validate(root, resolved["rebuild"])
    _validate_expectations(resolved["cases"], formulas)
    return resolved


def _expand_sections(resolved, entries):
    from promptc_formulas import variables

    descriptions, formulas = [], {}
    for group in ("definitions", "runs"):
        origins = {}
        merged = []
        for origin, part in entries:
            for record in part.get(group, []):
                name = record["name"]
                if name in origins:
                    raise ValueError(f"{origin}: duplicate {name} in {group} from {origins[name]}")
                origins[name] = origin
                merged.append(dict(record, source=origin))
        if merged:
            resolved[group] = merged
    for record in resolved.get("definitions", []):
        kind, name, body = record["kind"], record["name"], record["text"]
        descriptions.append(f"{kind.title()}: {name}\n{body}")
        if kind == "formula":
            formulas[name] = variables(body)
    _validate_expectations(resolved.get("runs", []), formulas)
    prose = [part["behavior"] for _, part in entries if part["behavior"]]
    resolved["behavior"] = "\n\n".join(prose + descriptions)
    resolved["examples"] = [ex for _, part in entries for ex in part["examples"]]
    return resolved


def _validate_expectations(cases, formulas):
    for case in cases:
        for example in case["examples"]:
            for field, spec in example["expect"].items():
                if isinstance(spec, dict) and "allclose" in spec:
                    tolerances = set(spec) - {"allclose"}
                    if (not tolerances or tolerances - {"atol", "rtol"} or
                            any(not number(spec[k]) or spec[k] < 0 for k in tolerances)):
                        raise ValueError(f"{case['source']}: invalid allclose tolerances for {field}")
                    try:
                        _numeric_shape(spec["allclose"])
                    except ValueError as error:
                        raise ValueError(f"{case['source']}: invalid allclose target for {field}: {error}") from error
                elif isinstance(spec, dict) and "formula" in spec:
                    name, inputs = spec["formula"], spec.get("inputs")
                    tolerance = spec.get("tolerance", 0)
                    if (set(spec) - {"formula", "inputs", "tolerance"} or
                            not isinstance(name, str) or name not in formulas or
                            not isinstance(inputs, dict) or inputs.keys() != formulas[name] or
                            not all(isinstance(v, str) and re.fullmatch(FIELD, v) for v in inputs.values()) or
                            not number(tolerance) or tolerance < 0):
                        raise ValueError(f"{case['source']}: invalid formula binding for {field}: {name}")
