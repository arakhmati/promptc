"""Workspace checks shared by the installed CLI and the source checkout."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tomllib

from promptc_audit import check_case
from promptc_contracts import resolve
from promptc_coverage import check_files


def _semantic(root, files):
    from promptc_semantic import analyze

    for source, prompt in sorted(files.items()):
        if prompt.parts[0] != "specs":
            rows = [dict(category="unsupported", code="binding", line=1,
                         message="Review the binding against its module interface manually.")]
        else:
            spec = resolve(root, root / prompt)
            for run in spec.get("runs", []):
                spec["examples"].extend(run["examples"])
            try:
                code = (root / source).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                rows = [dict(category="unsupported", code="encoding", line=1,
                             message="Cannot analyze non-UTF-8 source.")]
            else:
                rows = analyze(source.as_posix(), code, spec)
        for row in rows:
            yield dict(row, source=source.as_posix(), prompt=prompt.as_posix())


def _adapters(root):
    manifest = root / "promptc.toml"
    if not manifest.is_file():
        return {}
    table = tomllib.loads(manifest.read_text(encoding="utf-8")).get("examples", {})
    if not isinstance(table, dict) or not isinstance(table.get("adapters", {}), dict):
        raise ValueError("Expected [examples.adapters] in promptc.toml")
    adapters = table.get("adapters", {})
    for name, argv in adapters.items():
        if not (isinstance(argv, list) and argv and
                all(isinstance(arg, str) and arg.strip() and "\0" not in arg for arg in argv)):
            raise ValueError(f"Invalid adapter for {name}: expected a nonempty argument array")
    return adapters


def _examples(root, files):
    adapters = _adapters(root)
    for source, prompt in sorted(files.items()):
        if prompt.parts[0] != "specs":
            continue
        tree = resolve(root, root / prompt, example_origins=True)
        owner = dict(prompt=prompt.as_posix(), implementation=source.as_posix())
        origins = tree.get("example_origins")
        if origins is None:
            origins = [(owner["prompt"], i) for i in range(1, len(tree["examples"]) + 1)]
        for origin, index in origins:
            yield dict(owner, source=origin, name="Examples", example=index,
                       status="skipped", failures=[])
        formulas = {d["name"]: d["text"] for d in tree.get("definitions", []) if d["kind"] == "formula"}
        for run in tree.get("runs", []):
            case = dict(run, kind="scenario")
            name = case["name"]
            for index, example in enumerate(case["examples"], 1):
                if name not in adapters:
                    yield dict(owner, source=case["source"], name=name, example=index,
                               status="unsupported", failures=[{
                                   "error": f"Configure {name} in [examples.adapters] in promptc.toml"
                               }])
                    continue
                row = check_case(root, case, index, example, formulas, adapters[name], None)
                yield dict(row, **owner, status="failed" if row["failures"] else "passed")


def _check(args):
    root = Path(args.workspace).resolve()
    files = check_files(root)
    if args.action == "examples":
        rows = list(_examples(root, files))
        counts = Counter(passed=0, failed=0, skipped=0, unsupported=0)
        counts.update(row["status"] for row in rows)
        return dict(examples=rows, counts=counts, passed=not (counts["failed"] or counts["unsupported"]))
    if args.action == "drift":
        from promptc_drift import analyze
        rows = list(analyze(root, args.since, files))
        passed = not any(row["code"] == "unreviewed-source" for row in rows)
    else:
        rows = list(_semantic(root, files))
        passed = not args.strict or not any(row["category"] != "unsupported" for row in rows)
    return dict(diagnostics=rows, files=len(files), passed=passed,
                counts=Counter(row["category"] for row in rows))


def report(args):
    try:
        result = _check(args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        if not args.json:
            raise
        result = dict(error=str(exc), passed=False)
    result["action"] = args.action
    if args.json:
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    else:
        for row in result.get("diagnostics", []):
            print(f"{row['source']}:{row['line']} [{row['category']}/{row['code']}] "
                  f"{row['message']} ({row['prompt']})")
        for row in result.get("examples", []):
            if row["failures"]:
                print(f"{row['prompt']} ({row['source']}) {row['name']} #{row['example']} "
                      f"{row['status']}: {json.dumps(row['failures'])}")
        print(args.action, ", ".join(f"{n} {key}" for key, n in result["counts"].items()) or "no findings")
    if not result["passed"]:
        raise SystemExit(1)


def command(argv):
    action = argv[0]
    cli = argparse.ArgumentParser(prog="promptc " + action, description=__doc__)
    cli.set_defaults(action=action)
    cli.add_argument("workspace", nargs="?", default=".")
    cli.add_argument("--json", action="store_true")
    if action == "examples":
        cli.add_argument("--all", action="store_true", required=True,
                         help="run all configured file examples and count descriptive examples")
    else:
        cli.add_argument("--since", required=True, metavar="REV", help="compare the working tree to a Git commit")
    report(cli.parse_args(argv[1:]))
