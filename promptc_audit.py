"""Run executable application contracts against trusted local projects."""
import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from promptc_contracts import METRICS, number, read_json, resolve, workspace
from promptc_formulas import evaluate
from promptc_reconstruct import pack, rebuild


_MISSING = object()


def lookup(obj, path):
    for field in path.split("."):
        if isinstance(obj, dict) and field in obj:
            obj = obj[field]
        elif isinstance(obj, list) and field.isdecimal() and int(field) < len(obj):
            obj = obj[int(field)]
        else:
            return _MISSING
    return obj


def equal(a, b):
    """JSON numbers compare numerically. In particular true is not 1."""
    if number(a) and number(b):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def mismatch(field, expected, actual, comparison="equal"):
    def show(value):
        return "<missing>" if value is _MISSING else value
    return dict(field=field, expected=show(expected), actual=show(actual), comparison=comparison)


def differences(reference, current, path=""):
    if isinstance(reference, dict) and isinstance(current, dict):
        for key in sorted(reference.keys() | current.keys()):
            yield from differences(reference.get(key, _MISSING), current.get(key, _MISSING),
                                   f"{path}.{key}" if path else key)
    elif isinstance(reference, list) and isinstance(current, list) and len(reference) == len(current):
        for i, (a, b) in enumerate(zip(reference, current)):
            yield from differences(a, b, f"{path}.{i}")
    elif not equal(reference, current):
        yield mismatch(path, reference, current, "reference")


def metrics(observed):
    samples = observed.pop("samples_ms", None)
    if not isinstance(samples, list) or not samples or any(not number(x) or x < 0 for x in samples):
        raise ValueError("Expected a nonempty samples_ms array of finite nonnegative timings")
    n = len(samples)
    if METRICS & observed.keys() or not equal(observed.get("sample_count", n), n):
        raise ValueError("The adapter cannot override computed timing summaries or sample count")
    observed["sample_count"] = n
    try:
        total = math.fsum(samples)
    except OverflowError as exc:
        raise ValueError("Invalid timing total") from exc
    return {"mean_ms": total / n, "total_ms": total, "max_ms": max(samples),
            "p95_ms": sorted(samples)[math.ceil(.95 * n) - 1]}


def observe(folder, adapter, case, given):
    command = [sys.executable if arg == "{python}" else arg for arg in adapter]
    request = dict(kind=case["kind"], name=case["name"], given=given)
    timeout = 480 if case["kind"] == "performance" else 120
    try:
        result = subprocess.run(command, cwd=folder, input=json.dumps(request).encode(),
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Adapter failed: {exc}") from exc
    if result.returncode:
        detail = result.stderr[-2000:].decode(errors="replace").strip()
        raise ValueError(f"Adapter exited {result.returncode}: {detail}")
    observed = read_json(result.stdout.decode("utf-8"))
    if not isinstance(observed, dict):
        raise ValueError("Adapter must return one JSON object")
    return observed


def _first_difference(field, expected, actual, atol, rtol):
    """Compare a validated numeric tensor without broadcasting."""
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return mismatch(field, expected, actual, "shape")
        for index, (left, right) in enumerate(zip(expected, actual)):
            failure = _first_difference(f"{field}.{index}", left, right, atol, rtol)
            if failure:
                return failure
        return None
    if number(actual):
        if actual == expected:
            return None
        if atol or rtol:
            # Huge integers can round to the same float. Subtracting two
            # large floats can overflow even when the inputs are finite.
            if any(abs(n) > 2**53 for n in (expected, actual, atol, rtol)):
                from fractions import Fraction
                error = abs(Fraction(actual) - Fraction(expected))
                limit = Fraction(atol) + Fraction(rtol) * abs(Fraction(expected))
            else:
                error = abs(actual - expected)
                limit = atol + rtol * abs(expected)
            if error <= limit:
                return None
    return dict(mismatch(field, expected, actual, "allclose"), atol=atol, rtol=rtol)


def compare(observed, expect, formulas, limits):
    for field, expected in expect.items():
        actual = lookup(observed, field)
        if field in limits:
            if actual > expected:
                yield mismatch(field, expected, actual, "at most")
        elif isinstance(expected, dict) and "allclose" in expected:
            failure = _first_difference(field, expected["allclose"], actual,
                                        expected.get("atol", 0), expected.get("rtol", 0))
            if failure:
                yield failure
        elif isinstance(expected, dict) and "formula" in expected:
            formula = expected["formula"]
            args = {arg: lookup(observed, path) for arg, path in expected["inputs"].items()}
            missing = [expected["inputs"][k] for k, v in args.items() if v is _MISSING]
            if missing:
                for path in missing:
                    yield mismatch(path, "numeric input for " + formula, _MISSING)
                continue
            value = evaluate(formulas[formula], args)
            tolerance = expected.get("tolerance", 0)
            if not number(actual) or abs(value - actual) > tolerance:
                yield dict(mismatch(field, value, actual), formula=formula, tolerance=tolerance)
        elif not equal(actual, expected):
            yield mismatch(field, expected, actual)


def check_case(folder, case, index, example, formulas, adapter, baseline):
    kind = case["kind"]
    row = dict(name=case["name"], source=case["source"], example=index, failures=[])
    given, expect = example["given"], example["expect"]
    try:
        if kind == "formula":
            actual = {"result": evaluate(case["expression"], given)}
        else:
            actual = observe(folder, adapter, case, given)
        limits = {}
        if kind == "performance":
            actual.update(metrics(actual))
            limits = {k: v for k, v in expect.items() if k in METRICS}
            row["limits"] = limits
        row["observed"] = actual
        row["failures"].extend(compare(actual, expect, formulas, limits))
        if kind == "scenario" and baseline:
            reference = observe(baseline, adapter, case, given)
            row["failures"].extend(differences(reference, actual))
    except (ValueError, OverflowError) as exc:
        row["failures"].append({"error": str(exc)})
    return row


_SELECTION = {
    "formulas": {"formula"}, "scenarios": {"scenario"}, "performance": {"performance"},
    "drift": {"scenario", "formula"}, "audit": {"scenario", "formula", "performance"},
    "reconstruct": set(),
}
_GROUP = {"scenario": "scenarios", "performance": "performance", "formula": "formulas"}


def run_contract(action, root, contract, output=None, archive=None, sha256=None):
    if contract.get("kind") != "contract":
        raise ValueError("Expected a Contract prompt")
    result = {"action": action, "contract": contract["name"], "passed": True}
    recipe = contract.get("rebuild")
    if not recipe and (action in ("reconstruct", "pack") or archive):
        raise ValueError("This operation needs a Rebuild recipe")
    if action == "pack":
        return dict(result, archive=str(output), sha256=pack(root, recipe, output))
    selected = [c for c in contract["cases"] if c["kind"] in _SELECTION[action]]
    if (not selected and action not in ("reconstruct", "audit") or
            action == "drift" and not any(c["kind"] == "scenario" for c in selected)):
        raise ValueError(f"No applicable examples for {action}")
    live = any(c["kind"] != "formula" for c in selected)
    if live and "adapter" not in contract:
        raise ValueError("Executing scenarios or performance cases requires an Adapter")
    formulas = {c["name"]: c["expression"] for c in contract["cases"] if c["kind"] == "formula"}
    with ExitStack() as stack:
        def fresh(parent=None):
            return Path(stack.enter_context(tempfile.TemporaryDirectory(dir=parent)))

        folder, baseline = root, None
        if output:
            if output.exists() or output.is_symlink():
                raise ValueError(f"Destination already exists: {output}")
            output.parent.mkdir(parents=True, exist_ok=True)
        if recipe and (live or action in ("audit", "reconstruct")):
            folder = fresh(output.parent if output else None)
            if archive and action == "drift":
                baseline = fresh()
                result["reference"] = rebuild(root, recipe, baseline, archive, sha256, verify=False)
                archive, sha256 = None, None
            build = rebuild(root, recipe, folder, archive, sha256, verify=False)
            changed = [mismatch(name, expected, build["outputs"][name], "sha256")
                       for name, expected in recipe["outputs"].items() if build["outputs"][name] != expected]
            result["reconstruction"] = dict(build, differences=changed)
            if changed and action in ("audit", "reconstruct"):
                result["passed"] = False
        for case in selected:
            group = result.setdefault(_GROUP[case["kind"]], [])
            for index, example in enumerate(case["examples"], 1):
                row = check_case(folder, case, index, example, formulas, contract.get("adapter"), baseline)
                group.append(row)
                if row["failures"]:
                    result["passed"] = False
        if output and result["passed"]:
            folder.rename(output)
            result["output"] = str(output)
    return result


def report(result):
    if "archive" in result:
        print("Packed", result["archive"], result["sha256"])
    if "reconstruction" in result:
        build = result["reconstruction"]
        print(f"Rebuilt {len(build['outputs'])} artifacts from {build['files']} inputs")
        for change in build["differences"]:
            print("Artifact differs", json.dumps(change))
    if "reference" in result:
        print("Compared observations with archive", result["reference"]["sha256"])
    for group in _GROUP.values():
        cases = result.get(group, [])
        if cases:
            print(group, sum(not c["failures"] for c in cases), "passed of", len(cases))
        for case in cases:
            label = f"{case['source']} {case['name']} #{case['example']}"
            if "limits" in case:
                for name, limit in case["limits"].items():
                    print(label, name, f"{case['observed'][name]:.3f} <= {limit}")
            for row in case["failures"]:
                print(label, json.dumps(row))
    print(result["contract"], "passed" if result["passed"] else "FAILED")


def command(argv):
    action = argv[0]
    cli = argparse.ArgumentParser(prog="promptc " + action, description=__doc__)
    cli.add_argument("source", type=Path, help="application Contract .prompt file")
    cli.add_argument("--json", action="store_true", help="print a machine-readable report")
    cli.set_defaults(archive=None, sha256=None, output=None)
    if action in ("drift", "reconstruct"):
        cli.add_argument("--archive", type=Path, help="trusted prompt archive")
        cli.add_argument("--sha256", help="independent archive SHA-256")
    if action in ("pack", "reconstruct"):
        cli.add_argument("--output", type=Path, required=action == "pack",
                         help="archive file for pack or new directory for verified reconstruction")
    args = cli.parse_args(argv[1:])
    try:
        if (args.archive is None) != (args.sha256 is None):
            raise ValueError("Supply both --archive and --sha256")
        path = args.source.absolute()
        if path.suffix != ".prompt":
            raise ValueError("Expected a .prompt file")
        root = workspace(path)
        result = run_contract(action, root, resolve(root, path), args.output, args.archive, args.sha256)
    except (OSError, ValueError) as exc:
        if not args.json:
            raise
        result = {"passed": False, "action": action, "error": str(exc)}
    if args.json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        report(result)
    if not result["passed"]:
        raise SystemExit(1)
