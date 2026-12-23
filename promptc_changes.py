"""Git semantic reports and bounded edits of function implementations."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from promptc_language import contract_parts, surface
from promptc_native_api import _NON_CODE

GROUPS = ("functions", "classes", "variants", "traits", "variables", "constants")


def fingerprint(item):
    # Field and argument order is significant.
    data = json.dumps(item, separators=(",", ":"), ensure_ascii=False)
    return sha256(data.encode()).hexdigest()


def _git(folder, *args):
    proc = subprocess.run(["git", *args], cwd=folder, capture_output=True, timeout=30)
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace").strip())
    return proc.stdout


def report(base, as_json=False):
    from promptc import parse
    root = Path(_git(".", "rev-parse", "--show-toplevel").decode().rstrip("\n"))
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", base+"^{commit}").decode().strip()
    paths = set()
    for args in (("diff", "--no-renames", "--name-only", "-z", commit),
                 ("ls-files", "--others", "--exclude-standard", "-z")):
        paths.update(s.decode() for s in _git(root, *args, "--", "*.prompt").split(b"\0") if s)
    rows = []
    for name in sorted(paths):
        path = root / name
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"Prompt outside repository: {name}")
        old = _git(root, "ls-tree", "-z", commit, "--", ":(literal)"+name)
        try:
            before = parse(_git(root, "show", f"{commit}:{name}").decode()) if old else {}
            after = parse(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        rows.extend(changes(name, before, after))
    if as_json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            parts = [row["path"], row["name"], row["change"]]
            if row.get("details"):
                parts.append(", ".join(row["details"]))
            if row.get("breaking"):
                parts.append("potentially breaking")
            parts.append(row["action"])
            print("  ".join(parts))
        if not rows:
            print("No semantic prompt changes")
    return rows


def _details(before, after, prefix=""):
    """Keep signature edits small without losing ordering changes."""
    if isinstance(before, dict) and isinstance(after, dict):
        fields = []
        for key in dict.fromkeys([*before, *after]):
            name = prefix + "." + key if prefix else key
            if key not in before:
                fields.append("added " + name)
            elif key not in after:
                fields.append("removed " + name)
            else:
                fields.extend(_details(before[key], after[key], name))
        if not fields and list(before) != list(after):
            fields.append("reordered " + prefix)
        return fields
    return [prefix] if fingerprint(before) != fingerprint(after) else []


def changes(path, before, after):
    out = []

    def add(name, change, action, **more):
        out.append(dict(path=path, name=name, change=change, action=action, **more))

    if before == after and fingerprint(before) == fingerprint(after):
        return out
    tree = after or before
    status = "added" if not before else "removed" if not after else "changed"
    if "implementation" in tree:
        for name in sorted(set(before.get("functions", {})) | set(after.get("functions", {}))):
            if (before.get("functions", {}).get(name) != after.get("functions", {}).get(name)
                    or any(before.get(k) != after.get(k) for k in ("target", "architecture", "implementation"))):
                target = tree["target"] + ("."+tree["architecture"] if tree.get("architecture") else "")
                add(name, f"{target} strategy {status}", "regenerate", target=target)
    elif "kind" in tree or "binding" in tree:
        kind = tree.get("kind", "binding")
        action = {"contract":"audit", "test":"retest", "tests":"retest", "benchmark":"benchmark", "asset":"retest",
                  "binding":"relink"}.get(kind, "regenerate")
        add(tree.get("source") or tree.get("binding") or tree.get("function") or tree.get("name"),
            f"{kind} {status}", action)
    else:
        left, right = [contract_parts(t) for t in (before, after)]
        for group in GROUPS:
            a, b = left[0].get(group, {}), right[0].get(group, {})
            for name in sorted(a.keys() | b.keys()):
                old = before.get("visibility", {}).get(name)
                new = after.get("visibility", {}).get(name)
                info = dict(group=group, visibility=new or old)
                if name not in a or name not in b:
                    add(name, "added" if name in b else "removed", "regenerate",
                        breaking=name not in b and old == "public", **info)
                    continue
                if old != new:
                    add(name, f"{old} → {new}", "regenerate", breaking=old == "public", **info)
                previous, current = [{**t[group][name], "defaults": t.get("defaults", {}).get(name)}
                                     for t in (left[0], right[0])]
                details = _details(previous, current)
                if details:
                    add(name, "signature or value", "regenerate", breaking=old == "public",
                        details=details, before=previous, after=current, **info)
                for index, kind, action in ((1, "behavior", "regenerate"), (2, "examples", "retest")):
                    if left[index].get(name) != right[index].get(name):
                        add(name, kind, action, **info)
                if before[group][name].get("complexity") != after[group][name].get("complexity"):
                    add(name, "complexity", "relock", **info)
        for key in ("package", "module", "uses", "imports", "exports", "requires"):
            if before.get(key) != after.get(key):
                add(key, status, "regenerate")
        if not out:
            add(Path(path).stem, "metadata", "relock")
    return out


# Use byte offsets throughout so comments and strings may contain UTF-8.
_JS_TOKEN = re.compile(
    rb"(?P<skip>\s+|//[^\r\n]*|/\*.*?\*/)"
    rb"""|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|`(?:\\.|[^`\\])*`"""
    rb"|[\w$]+|.", re.S)
_JS_NAME = r"[A-Za-z_$][\w$]*"
_JS_HEADER = re.compile((rf"(?:export )?function ({_JS_NAME}) \( "
                         rf"((?:{_JS_NAME} (?:, {_JS_NAME} )*)?)\)").encode())
_JS_SLASH = re.compile(rb"[^\r\n]*/")


def _javascript(data, names):
    """Recognize a conservative subset of standalone ES module declarations."""
    if data.startswith(b"#!") or b"\xe2\x80\xa8" in data or b"\xe2\x80\xa9" in data:
        return {}, {}
    pairs = {b"(": b")", b"[": b"]", b"{": b"}"}
    stack, header = [], []
    bodies, parameters = {}, {}
    active = None
    for token in _JS_TOKEN.finditer(data):
        if token.lastgroup == "skip":
            continue
        word = token[0]
        # A regex literal needs a closing slash on the same physical line.
        # Multiple divisions on one line also trigger the safe whole-file path.
        if word == b"/" and (data.startswith(b"/*", token.start()) or _JS_SLASH.match(data, token.end())):
            return {}, {}
        if word in (b"'", b'"', b"`", b"\\") or (word.startswith(b"`") and b"${" in word):
            return {}, {}
        if not stack and word == b"{":
            match = _JS_HEADER.fullmatch(b" ".join(header))
            if match:
                active = match[1].decode(), match[2], token.start()
        if word in pairs:
            stack.append(pairs[word])
        elif word in pairs.values():
            if not stack or stack.pop() != word:
                return {}, {}
            if not stack and active:
                name, args, start = active
                if name in names:
                    bodies[name] = (start, token.end()) if name not in bodies else None
                    parameters[name] = args
                active = None
                header.clear()
                continue
        if not stack and word == b";":
            header.clear()
        elif not active:
            header.append(word)
    if stack:
        return {}, {}
    return {k: v for k, v in bodies.items() if v}, parameters


def spans(data, target, names):
    """Return unique definitions. Native and JavaScript edits replace only the body."""
    if target == "JavaScript":
        return _javascript(data, names)[0]
    text = data.decode()
    result = {}
    if target == "Python":
        lines = data.splitlines(keepends=True)
        starts = [0]
        for line in lines:
            starts.append(starts[-1] + len(line))
        for node in ast.parse(data).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
                first = node.decorator_list[0] if node.decorator_list else node
                stop = starts[node.end_lineno-1] + node.end_col_offset
                span = (starts[first.lineno-1], stop)
                result[node.name] = span if node.name not in result else None
    elif target in ("Rust", "C++", "C", "CUDA"):
        mask = _NON_CODE.sub(lambda m: " "*len(m[0]), text)
        for name in names:
            prefix = r"\bfn\s+" if target == "Rust" else r"\b"
            pattern = prefix + re.escape(name) + r"\s*(?:<[^;{}()]*>)?\s*\([^;{}]*?\)\s*(?:noexcept\s*|->[^;{}]*)?\{"
            matches = []
            for hit in re.finditer(pattern, mask):
                # A call in an if/while condition can precede a block too.
                head = mask[hit.start():hit.end()]
                if head.count("(") == head.count(")"):
                    matches.append(hit)
            if len(matches) != 1:
                continue
            start = matches[0].end()-1
            level = 0
            for pos in range(start, len(mask)):
                level += (mask[pos] == "{") - (mask[pos] == "}")
                if level == 0:
                    result[name] = (len(text[:start].encode()), len(text[:pos+1].encode()))
                    break
    return {k:v for k,v in result.items() if v}


def revisions(tree, data, target, strategy, symbol=None):
    api, behavior, examples = contract_parts(tree)
    functions = tree["functions"]
    names = {n: symbol or n for n in functions}
    locations = spans(data, target, set(names.values()))
    result = {}
    for key, alias in names.items():
        signature = [tree["visibility"][key], api["functions"][key], tree.get("defaults", {}).get(key)]
        extent = locations.get(alias)
        source = data[slice(*extent)] if extent else data
        result[key] = dict(signature=fingerprint(signature), behavior=fingerprint(behavior[key]),
                           examples=fingerprint(examples[key]), strategy=fingerprint(strategy.get(key)),
                           contract=fingerprint([signature, functions[key]]),
                           implementation=sha256(source).hexdigest(), scope="function" if extent else "file")
    return result


def select_functions(tree, saved, data, target, guidance, changed):
    if not changed or set(changed) != {"behavior"} or target not in ("Python", "C++", "Rust", "JavaScript"):
        return []
    if sha256(data).hexdigest() != saved.get("output_sha256"):
        return []
    old = saved.get("functions", {})
    new = revisions(tree, data, target, guidance)
    if new.keys() != old.keys():
        return []
    if saved.get("inputs", {}).get("other_behavior") != other_behavior(tree):
        return []
    selected = [key for key in new if new[key]["behavior"] != old[key]["behavior"]]
    return selected if all(new[key]["scope"] == "function" for key in selected) else []


def other_behavior(tree):
    return fingerprint({g: {n: obj.get("behavior") for n,obj in tree.get(g, {}).items()}
                        for g in ("classes", "traits")})


def visible_api(tree, caller):
    return fingerprint(contract_parts(surface(tree, caller))[0])


def splice(previous, candidate, target, names):
    names = set(names)
    if target == "JavaScript":
        old, old_params = _javascript(previous, names)
        new, new_params = _javascript(candidate, names)
        for key in old.keys() & new.keys():
            if old_params[key] != new_params[key]:
                raise ValueError("Scoped edit changes JavaScript parameters for " + key)
    else:
        old, new = spans(previous, target, names), spans(candidate, target, names)
    missing = names - (old.keys() & new.keys())
    if missing:
        raise ValueError("Cannot isolate a unique definition for " + ", ".join(sorted(missing)))
    end = len(previous)
    for key in sorted(names, key=lambda n: old[n], reverse=True):
        start, stop = old[key]
        if stop > end:
            raise ValueError("Overlapping function definitions")
        previous = previous[:start] + candidate[slice(*new[key])] + previous[stop:]
        end = start
    return previous
