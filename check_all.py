"""Run python3 check_all.py to check all published examples and the standard library."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import promptc
import promptc_targets


ROOT = Path(__file__).resolve().parent
LANGUAGES = {"Python", "Rust", "C++"}
RELAY = ROOT / "src/relay.prompt"
PYTHON = [sys.executable, "-B"]


SOURCE_SUFFIXES = {
    ".py", ".pyw", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
    ".rs", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".hxx",
    ".cu", ".cuh", ".s", ".asm", ".html", ".wgsl", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
    ".rb", ".pl", ".lua", ".r", ".psm1", ".ksh", ".tcl", ".awk", ".go", ".java", ".swift", ".zig",
}
IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
                ".ruff_cache", "build", "dist", "node_modules", "target"}


def check_files(root):
    """Return the unique prompt for each source, including files not yet in Git."""
    import tomllib

    root = Path(root).resolve()
    manifest = root / "promptc.toml"
    workspace = tomllib.loads(manifest.read_text(encoding="utf-8")).get("workspace", {}) if manifest.is_file() else {}
    extensions = SOURCE_SUFFIXES | promptc_targets.SOURCE_SUFFIXES
    if manifest.is_file():
        languages = tomllib.loads(manifest.read_text(encoding="utf-8")).get("languages")
        extensions = extensions | {p["extension"].lower() for p in promptc_targets.profiles(languages).values()}
    config = workspace.get("configuration_files", [])
    if not isinstance(config, list) or any(
            not isinstance(item, str) or Path(item).is_absolute() or ".." in Path(item).parts
            or any(c in item for c in "*?[]") or not (root / item).is_file() for item in config):
        raise ValueError("workspace.configuration_files requires exact relative file paths")
    settings = {Path(item) for item in config}
    sources, prompts, generated = set(), set(), set()
    for parent, folders, files in os.walk(root):
        # Another process may be running examples in a temporary copy.
        instance_dir = Path(parent).is_relative_to(root / "generated")
        folders[:] = [name for name in folders if name not in IGNORED_DIRS
                      and not (instance_dir and name.startswith(promptc.STAGING_PREFIX))]
        for filename in files:
            path = (Path(parent) / filename).relative_to(root)
            if path.as_posix() in {"relay.html", "Tidelock.html", "Emberline.html"}:
                continue
            if path.parts[0] == "generated":
                generated.add(path)
            if path.suffix == ".prompt":
                prompts.add(path)
            elif path in settings:
                continue
            elif path.suffix.lower() in extensions:
                sources.add(path)
            elif (root / path).is_file():
                # A script with a custom extension can be run by its interpreter
                # even when it has no executable bit in Git.
                with (root / path).open("rb") as stream:
                    if stream.read(2) == b"#!":
                        sources.add(path)

    covered, declarations, contracts, mirrors = {}, {}, set(), {}

    def assign(source, spec):
        if source not in sources or spec not in prompts:
            raise ValueError(f"Missing source or prompt for {source} and {spec}")
        if source in covered:
            raise ValueError(f"Duplicate prompts for {source}: {covered[source]} and {spec}")
        if spec in covered.values():
            raise ValueError(f"Expected a dedicated prompt for {source}, {spec} already in use")
        covered[source] = spec

    for spec in sorted(prompts):
        if spec.parts[0] == "contracts":
            from promptc_contracts import resolve
            tree = resolve(root, root / spec)
            if tree.get("kind") != "contract":
                raise ValueError(f"Expected Contract in {spec}")
            contracts.add(spec)
        elif spec.parts[0] == "specs":
            if spec.name.endswith(".section.prompt"):
                continue
            try:
                tree = promptc.file_specification(root, root / spec)
            except (KeyError, ValueError) as error:
                raise ValueError(f"Invalid file specification {spec}: {error}") from error
            contracts.update(Path(p) for p in tree.get("dependencies", []))
            source = Path(tree["source"])
            if tree["kind"] == "source":
                mirrors[source] = spec
            else:
                assign(source, spec)
        else:
            declarations[spec] = promptc.parse((root / spec).read_text(encoding="utf-8"))

    for path in sorted(generated):
        if path.name.endswith(".lock.json"):
            name = path.name.removesuffix(".lock.json")
            record = json.loads((root / path).read_bytes())
            if not isinstance(record, dict) or record.get("source") != name + ".prompt":
                raise ValueError(f"Wrong module source in {path}")
            matches = [Path(folder) / record["source"] for folder in ("src", "stl")]
            matches = [p for p in matches if p in prompts]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one module prompt for {path}")
            spec = matches[0]
            if "functions" not in declarations[spec] or "binding" in declarations[spec]:
                raise ValueError(f"Expected a module in {spec}")
            contracts.add(spec)
            output = record.get("output")
            if not isinstance(output, str) or Path(output).name != output or Path(output).stem != name:
                raise ValueError(f"Wrong module output in {path}")
            source = path.parent / output
            if source not in mirrors:
                raise ValueError(f"Missing dedicated Source prompt for {source}")
            assign(source, mirrors[source])
            if (record.get("source_sha256") != promptc.digest((root / spec).read_bytes())
                    or record.get("output_sha256") != promptc.digest((root / source).read_bytes())):
                raise ValueError(f"Stale coverage for {source} from {spec}")
        elif path.name == "instance.toml":
            config = tomllib.loads((root / path).read_text(encoding="utf-8"))
            bindings = config.get("bindings", {})
            if not isinstance(bindings, dict) or any(not isinstance(b, dict) for b in bindings.values()):
                raise ValueError(f"Expected caller-scoped bindings in {path}")
            for links in bindings.values():
                for module, binding in links.items():
                    if not isinstance(binding, dict):
                        raise ValueError(f"Expected a binding for {module} in {path}")
                    if binding.get("via") != "pybind11":
                        continue
                    if not isinstance(binding.get("prompt"), str):
                        raise ValueError(f"Missing binding prompt for {module} in {path}")
                    spec = Path(binding["prompt"])
                    assign(path.parent / f"{module}.bind.cpp", spec)
                    if declarations.get(spec, {}).get("binding") != module:
                        raise ValueError(f"Expected Binding {module} in {spec}")

    missing = sorted(sources - covered.keys())
    if missing:
        raise ValueError("Missing prompt for " + ", ".join(map(str, missing)))
    for spec, tree in declarations.items():
        if "implementation" in tree or tree.get("kind") in ("tests", "benchmark"):
            owner = spec.with_name((tree.get("implementation") or tree["module"]) + ".prompt")
            if owner not in contracts:
                raise ValueError(f"Orphan supplementary prompt {spec}")
            contracts.add(spec)
    orphaned = sorted(prompts - set(covered.values()) - contracts)
    if orphaned:
        raise ValueError("Orphan prompt " + ", ".join(map(str, orphaned)))
    return covered


def driver(action, src, *selection):
    subprocess.run([*PYTHON, ROOT / "promptc.py", action, src, *selection],
                   cwd=ROOT, check=True)


def check_prompt(src, source_only):
    print(f"Checking {src.relative_to(ROOT)}", flush=True)
    tree = promptc.parse(src.read_text(encoding="utf-8"))
    if {"language", "targets"} & tree.keys() or promptc.legacy_targets(src.read_text(encoding="utf-8")):
        raise ValueError(f"{src} still declares a compilation target")
    snapshot = src.with_suffix(".ast.json")
    saved = json.loads(snapshot.read_bytes())
    if json.dumps(saved, sort_keys=True) != json.dumps(tree, sort_keys=True):
        raise ValueError(f"Stale AST in {snapshot}. Refresh with promptc.py ast {src}")
    if "binding" in tree or "implementation" in tree or tree.get("kind") in ("tests", "benchmark"):
        driver("check", src)
        return 0, 0, 0
    project = promptc.Project.find(src)
    instances = project.instances("all", None, [])
    if project.private:
        driver("verify", src, "--instance", "all")
        return 0, promptc.example_count(tree), len(instances)
    required = project.config["projects"][project.name].get("targets", LANGUAGES)
    missing = {project.language(t) for t in required} - {lang for _, lang in project.instances(None, "all", [])}
    if missing:
        raise ValueError(f"Missing {sorted(missing)} instances for {src}")
    driver("verify", src, "--instance", "all")
    if not source_only:
        driver("test", src, "--target", "all")
    from argparse import Namespace
    from promptc_browser import browser_instances
    browsers = browser_instances(promptc.load_module(src), Namespace(instance="all", target=None))
    return promptc.example_count(tree), 0, len(instances) + len(browsers)


def check_relay():
    driver("build", RELAY, "--target", "all")
    build = ROOT / "build" / "relay"
    binary = "relay.exe" if os.name == "nt" else "relay"
    programs = {
        "python": [*PYTHON, build / "python" / "relay.py"],
        "rust": [build / "rust" / binary],
        "cpp": [build / "cpp" / binary],
    }
    with TemporaryDirectory() as folder:
        pages = {}
        for name, command in programs.items():
            path = Path(folder) / f"{name}.html"
            subprocess.run([*command, "--export", path], cwd=folder, check=True, timeout=60)
            pages[name] = path.read_bytes()
        if not pages["python"]:
            raise ValueError("Relay exported an empty page")
        for name in ("rust", "cpp"):
            if pages[name] != pages["python"]:
                raise ValueError(f"Relay {name} export differs from Python")
        print(f"All three Relay exports match byte for byte ({len(pages['python']):,} bytes).")


def check_mixed():
    host = ROOT / "src/similarity.prompt"
    for action in ("verify", "test", "build"):
        driver(action, host, "--instance", "accelerated")
    driver("build", host, "--target", "all")
    # Exercise the installed extension and the host in a fresh interpreter.
    for folder, native in (("accelerated", True), ("python", False)):
        probe = """
import importlib.machinery, sys
sys.path.insert(0, sys.argv[1])
import similarity, vectors
native = isinstance(vectors.__loader__, importlib.machinery.ExtensionFileLoader)
assert native == (sys.argv[2] == 'True'), vectors.__file__
assert similarity.vectors is vectors
assert not hasattr(vectors, 'check_size') and not hasattr(vectors, 'detail')
assert similarity.squared_distance([1, 2], [4, 6]) == 25
print("Verified import", vectors.__file__)
"""
        subprocess.run([*PYTHON, "-I", "-c", probe, ROOT / "build" / "similarity" / folder, str(native)],
                       check=True, timeout=15)


def check_signal_gpu():
    """Exercise the native client, the binding and the Python program on CUDA hardware."""
    host = ROOT / "src/signal_report.prompt"
    select = ("--instance", "hybrid")
    for name in ("extrema", "variation", "energy", "signal_ops"):
        driver("test", ROOT / f"src/{name}.prompt", *select)
    driver("test", host, *select)
    driver("build", host, *select)
    folder = ROOT / "build/signal_report/hybrid"
    probe = """
from importlib.machinery import ExtensionFileLoader
import sys
sys.path.insert(0, sys.argv[1])
import signal_ops, signal_report
assert isinstance(signal_ops.__loader__, ExtensionFileLoader), signal_ops.__file__
assert signal_report.signal_ops is signal_ops
assert {s for s in dir(signal_ops) if not s.startswith('_')} == {'Metrics', 'analyze'}
for n in (0, 1, 31, 32, 33, 255, 256, 257, 1025, 1048577):
    samples = [((i * 4093) % 65536) - 32768 for i in range(n)]
    expected = (min(samples, default=0), max(samples, default=0),
                sum(abs(a - b) for a, b in zip(samples, samples[1:])),
                sum(x * x for x in samples))
    m = signal_ops.analyze(samples=samples)
    assert isinstance(m, signal_ops.Metrics)
    assert (m.minimum, m.maximum, m.variation, m.energy) == expected, (n, expected)
print("Verified CUDA metrics through", signal_ops.__file__)
"""
    subprocess.run([*PYTHON, "-I", "-c", probe, folder], check=True, timeout=120)
    result = subprocess.check_output([*PYTHON, folder / "signal_report.py", "-3", "1", "1", "-2"],
                                     text=True, timeout=30)
    if result != "min=-3 max=1 variation=7 energy=15\n":
        raise ValueError(f"Unexpected hybrid CLI result {result!r}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--with-cuda", action="store_true", help="Also run the five-language GPU example")
    mode.add_argument("--source-only", action="store_true",
                     help="Check ASTs, public APIs, bindings and hashes without executing implementations")
    mode.add_argument("--list-sources", action="store_true",
                      help="Show the source and prompt for every module, test and script")
    args = cli.parse_args()
    coverage = check_files(ROOT)
    if args.list_sources:
        for source, spec in sorted(coverage.items()):
            print(f"{source} -> {spec}")
        return
    print(f"Matched {len(coverage)} source files to {len(set(coverage.values()))} prompts.", flush=True)
    if not args.source_only:
        tests = unittest.defaultTestLoader.discover(str(ROOT))
        result = unittest.TextTestRunner().run(tests)
        if not result.wasSuccessful():
            sys.exit(1)
    sources = []
    for folder in ("stl", "src", "bindings"):
        found = sorted((ROOT / folder).rglob("*.prompt"))
        if not found:
            raise ValueError(f"No .prompt files found in {folder}/")
        sources.extend(found)
    checks = [check_prompt(src, args.source_only) for src in sources]
    cases, private_cases, snapshots = map(sum, zip(*checks))
    print(f"Verified {len(sources)} ASTs, {snapshots} source snapshots, "
          f"{cases} portable and {private_cases} private example specifications.")
    if not args.source_only:
        check_relay()
        check_mixed()
        if args.with_cuda:
            check_signal_gpu()
            for module in ("fire_grid", "wildfire", "emberline"):
                driver("test", ROOT / f"src/{module}.prompt", "--instance", "hybrid")
        else:
            print("Skipped GPU execution. Use --with-cuda on a Linux x86-64 CUDA machine.")
        print(f"Ran {cases} example specifications across the configured targets and checked Python/C++ bindings.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
