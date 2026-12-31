"""Compare a validated workspace with a Git revision without executing source."""
import ast
from copy import copy
import json
import os
from pathlib import Path
import re

from promptc_changes import _git
from promptc_contracts import resolve


def _baseline(root, revision):
    if not revision.strip() or revision.startswith("-"):
        raise ValueError("Expected a Git revision")
    commit = _git(root, "rev-parse", "--verify", "--end-of-options",
                  revision + "^{commit}").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError(f"Expected a single Git commit for {revision!r}")

    # Relative paths and NUL separators also work below the repository root.
    blobs = {}
    for entry in _git(root, "ls-tree", "-rz", commit, "--", ".").split(b"\0"):
        if entry:
            metadata, name = entry.split(b"\t", 1)
            _, kind, oid = metadata.split()
            if kind == b"blob":
                blobs[Path(os.fsdecode(name))] = oid.decode()
    diff = _git(root, "diff", "--relative", "--no-renames", "--no-ext-diff",
                "--no-textconv", "--name-only", "-z", commit, "--", ".")
    return blobs, {Path(os.fsdecode(name)) for name in diff.split(b"\0") if name}


def _signatures(body, prefix=""):
    for node in body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if node.name.startswith("_") and node.name != "__init__":
            continue
        name = prefix + node.name
        header = copy(node)
        header.body = []
        yield name, (ast.dump(header), node.lineno)
        if isinstance(node, ast.ClassDef):
            yield from _signatures(node.body, name + ".")


def _details(tree):
    evidence = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.BinOp, ast.UnaryOp, ast.AugAssign)):
            key = "calculation"
        elif isinstance(node, ast.Constant):
            key = "constant"
        elif isinstance(node, (ast.If, ast.IfExp, ast.While, ast.Assert)):
            key, node = "constraint", node.test
        elif isinstance(node, ast.Compare):
            key = "constraint"
        elif isinstance(node, (ast.Raise, ast.ExceptHandler)):
            key = "error"
        else:
            continue
        evidence.setdefault(key, []).append((ast.dump(node), node.lineno))
    return evidence


def _python_changes(before, after, spec, report):
    previous = dict(_signatures(before.body))
    current = dict(_signatures(after.body))
    for name in sorted(previous.keys() | current.keys()):
        old = previous.get(name, (None, 1))[0]
        new, line = current.get(name, (None, 1))
        if old != new:
            report("signature-changed", f"Review the public interface of {name}.", line, symbol=name)
        if new is None:
            identifier = name.split(".")[-1]
            evidence = [spec.get(k) for k in ("behavior", "examples", "runs")]
            if re.search(rf"\b{re.escape(identifier)}\b", json.dumps(evidence, ensure_ascii=False)):
                report("stale-reference", f"Check references to removed {name}.",
                       category="heuristic", symbol=name)

    previous, current = _details(before), _details(after)
    for key in sorted(previous.keys() | current.keys()):
        old, new = previous.get(key, []), current.get(key, [])
        # Ignore line movement and report just the first difference per rule.
        for i, (value, line) in enumerate(new):
            if i >= len(old) or value != old[i][0]:
                break
        else:
            if len(old) == len(new):
                continue
            line = 1
        report(key + "-changed", f"Review the {key} change and its examples.", line)


def _examples_unchanged(root, paths, blobs, changed):
    from promptc import parse

    def examples(text):
        tree = parse(text)
        # Compare structured content, including distinctions like true and 1.
        return json.dumps([tree.get(k) for k in ("imports", "examples", "runs")], sort_keys=True)

    for path in paths:
        if path not in blobs:
            return False
        if path in changed:
            old = _git(root, "cat-file", "blob", blobs[path])
            try:
                if examples(old.decode()) != examples((root / path).read_text(encoding="utf-8")):
                    return False
            except ValueError:
                # Historical prompts can predate the current grammar.
                return False
    return True


def analyze(root, revision, files):
    """Return drift diagnostics in source order. Only unreviewed-source gates CI."""
    blobs, changed = _baseline(root, revision)
    rows = []

    def modified(path):
        # Coverage includes new files even if they are not in Git's index.
        return path in changed or path not in blobs

    for source, prompt in sorted(files.items()):
        def report(code, message, line=1, category="deterministic", **extra):
            rows.append(dict(source=source.as_posix(), prompt=prompt.as_posix(), line=line,
                             category=category, code=code, message=message, **extra))

        spec = resolve(root, root / prompt)
        dependencies = [Path(p) for p in spec.get("dependencies", [])]
        shared = [p for p in dependencies if modified(p)]
        for path in shared:
            report("shared-changed", f"Review this consumer of {path} and rerun its examples.")
        if not modified(source):
            continue
        if not modified(prompt) and not shared:
            report("unreviewed-source", "Source changed without a prompt edit. Review the specification.")
        if source not in blobs:
            report("source-added", "Check examples for this new source.")
            continue
        if source.suffix.lower() not in {".py", ".pyw"}:
            report("unsupported-language", "Review changes manually. AST comparison requires Python.",
                   category="unsupported")
            continue
        old = _git(root, "cat-file", "blob", blobs[source])
        try:
            before = ast.parse(old)
            after = ast.parse((root / source).read_bytes())
        except (SyntaxError, ValueError, RecursionError) as exc:
            report("syntax-error", f"Cannot compare Python syntax: {exc}",
                   getattr(exc, "lineno", None) or 1, category="unsupported")
            continue
        _python_changes(before, after, spec, report)
        if ((spec.get("examples") or spec.get("runs"))
                and ast.dump(before) != ast.dump(after)
                and _examples_unchanged(root, [prompt, *dependencies], blobs, changed)):
            report("stale-example", "Examples are unchanged. Check inputs and expected results.",
                   category="heuristic")

    # A deleted pair no longer appears in the current coverage inventory.
    for source in sorted(changed & blobs.keys()):
        prompt = Path("specs") / (source.as_posix() + ".prompt")
        if prompt in blobs and not (root / source).exists():
            rows.append(dict(source=source.as_posix(), prompt=prompt.as_posix(), line=1,
                             category="deterministic", code="source-removed",
                             message="Check references to this removed or renamed source."))
    return sorted(rows, key=lambda row: row["source"])
