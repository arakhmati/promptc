"""Measure verified code and select a correct configuration by median elapsed time."""
import ast
import copy
import hashlib
import itertools
import json
import math
import platform
import random
import statistics
import sys
import time

from promptc_trials import equivalent, exercise, generate, load, parse_suite, validate_suite


def configurations(explore):
    if any(not name.startswith("_") or name.startswith("__") or not name.isidentifier()
           or not isinstance(values, list) or not values
           or any(type(v) not in (bool, int, float, str) or (type(v) is float and not math.isfinite(v))
                  for v in values)
           for name, values in explore.items()):
        raise ValueError("Explore must specify nonempty lists of private scalar constants")
    if math.prod(map(len, explore.values())) > 256:
        raise ValueError("Explore at most 256 configurations per run")
    return [dict(zip(explore, values)) for values in itertools.product(*explore.values())]


def configure(source, settings):
    """Only replace simple, unambiguous private literal defaults."""
    configurations({k: [v] for k, v in settings.items()})
    lines = source.splitlines(keepends=True)
    touched = set()
    module = ast.parse(source)
    for name, value in settings.items():
        matches = [item for item in module.body if isinstance(item, ast.Assign)
                   and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                   and item.targets[0].id == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one module constant {name}")
        node = matches[0]
        if node.lineno in touched:
            raise ValueError("Tune only one setting per line")
        touched.add(node.lineno)
        if node.lineno != node.end_lineno or type(ast.literal_eval(node.value)) is not type(value):
            raise ValueError(f"Expected same-type, single-line literal for {name}")
        line = lines[node.lineno - 1].encode()
        lines[node.lineno - 1] = (line[:node.value.col_offset] + repr(value).encode()
                                  + line[node.value.end_col_offset:]).decode()
    return "".join(lines)


def validate_policy(benchmark):
    perf = benchmark["performance"]
    if perf.keys() - {"warmup", "repeats", "maximum_median_ms", "maximum_p95_ms",
                      "minimum_calls_per_second", "minimum_speedup"}:
        raise ValueError("Unknown performance goal")
    for key, value in perf.items():
        if key in ("warmup", "repeats"):
            if type(value) is not int or not int(key == "repeats") <= value <= 10000:
                raise ValueError(f"Invalid {key}")
        elif type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid performance goal {key}")
    return configurations(benchmark["explore"])


def measure(invoke, inputs, expected, benchmark):
    perf = benchmark["performance"]
    times = []
    warm = perf.get("warmup", 2)
    for iteration in range(warm + perf.get("repeats", 9)):
        args = copy.deepcopy(inputs)
        start = time.perf_counter_ns()
        result = invoke(**args)
        elapsed = time.perf_counter_ns() - start
        if args != inputs or not equivalent(result, expected, benchmark.get("accuracy", {})):
            raise ValueError("Incorrect benchmark result or input mutation")
        if iteration >= warm:
            times.append(elapsed)
    median = max(1, statistics.median(times))
    return {"median_ms": median / 1e6, "p95_ms": sorted(times)[math.ceil(len(times)*0.95)-1] / 1e6,
            "calls_per_second": 1e9 / median}


def pick(rows, perf, baseline):
    passing = []
    for row in rows:
        if "error" in row:
            continue
        row["speedup"] = baseline / row["median_ms"]
        row["passed"] = (row["median_ms"] <= perf.get("maximum_median_ms", math.inf)
                         and row["p95_ms"] <= perf.get("maximum_p95_ms", math.inf)
                         and row["calls_per_second"] >= perf.get("minimum_calls_per_second", 0)
                         and row["speedup"] >= perf.get("minimum_speedup", 0))
        if row["passed"]:
            passing.append(row)
    return min(passing, key=lambda r: r["median_ms"], default=None)


def evaluate(module, source, directory, *, tune=False, apply=False):
    path = module.path.with_suffix(".bench.prompt")
    test_path = module.path.with_suffix(".test.prompt")
    bench = parse_suite(path.read_text())
    suite = parse_suite(test_path.read_text())
    fn = validate_suite(bench, module.tree, path)
    validate_suite(suite, module.tree, test_path)
    if not fn.get("pure") or suite["function"] != bench["function"] or not suite.get("reference"):
        raise ValueError("Provide a pure function and matching tests with an independent reference")
    variants = validate_policy(bench)
    name = bench["function"]
    data = generate(bench["inputs"], random.Random(bench.get("seed", 0)))
    reference = load(test_path.with_name(suite["reference"]), "_benchmark_reference")
    expected = getattr(reference, name)(**copy.deepcopy(data))
    sys.path.insert(0, str(source.parent))
    try:
        candidate = load(source, "_benchmark_candidate")
        src = source.read_bytes().decode()
        function = getattr(candidate, name)
        defaults = {k: getattr(candidate, k, None) for k in bench["explore"]}
        count = exercise(suite, test_path, fn, function)
        baseline = measure(function, data, expected, bench)
        rows = []
        for settings in variants if tune else [defaults]:
            row = {"settings": settings}
            try:
                configure(src, settings)
                for key, value in settings.items():
                    setattr(candidate, key, value)
                exercise(suite, test_path, fn, function)
                row.update(measure(function, data, expected, bench))
            except (ValueError, ArithmeticError, TypeError, RuntimeError, IndexError) as exc:
                row["error"] = str(exc)[:600]
            rows.append(row)
    finally:
        sys.path.pop(0)
    winner = pick(rows, bench["performance"], baseline["median_ms"])
    report = {"function": name, "platform": platform.platform(), "python": sys.version.split()[0],
              "source_sha256": hashlib.sha256(src.encode()).hexdigest(), "benchmark": bench,
              "test_sha256": hashlib.sha256(test_path.read_bytes()).hexdigest(),
              "cases_per_variant": count, "baseline": baseline, "candidates": rows, "best": winner}
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / (module.path.stem + (".tune.json" if tune else ".bench.json"))
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not winner:
        raise ValueError(f"No correct candidate met all performance goals. See {output}")
    if apply:
        return configure(src, winner["settings"]).encode(), winner["settings"]
