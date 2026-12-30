"""Static prompt coverage for existing workspaces and generated modules."""

import argparse
import json
import os
from pathlib import Path

import promptc
import promptc_targets


SOURCE_SUFFIXES = {
    ".py", ".pyw", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
    ".rs", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".hxx",
    ".cu", ".cuh", ".s", ".asm", ".html", ".wgsl", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
    ".rb", ".pl", ".lua", ".r", ".psm1", ".ksh", ".tcl", ".awk", ".go", ".java", ".swift", ".zig",
}
IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
                ".ruff_cache", "build", "dist", "node_modules", "target"}


def check_files(root, *, exports=()):
    """Return the unique prompt for each source, including files not yet in Git."""
    import tomllib

    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"Expected workspace directory: {root}")
    manifest = root / "promptc.toml"
    if not manifest.resolve().is_relative_to(root):
        raise ValueError("Manifest outside workspace")
    data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    workspace = data.get("workspace", {})
    if not isinstance(workspace, dict):
        raise ValueError("Expected a workspace table")
    extensions = SOURCE_SUFFIXES | promptc_targets.SOURCE_SUFFIXES
    if "languages" in data:
        profiles = promptc_targets.profiles(data["languages"])
        extensions = extensions | {p["extension"].lower() for p in profiles.values()}
    excluded = workspace.get("exclude_directories", [])
    if not isinstance(excluded, list) or any(
            not isinstance(item, str) or not item or Path(item).anchor
            or set(item.split("/")) & {"", ".", ".."} or any(c in item for c in "*?[]\\")
            or not (root / item).resolve().is_relative_to(root)
            or (root / item).exists() and not (root / item).is_dir()
            for item in excluded):
        raise ValueError("workspace.exclude_directories requires exact relative directory paths")
    excluded = {root / item for item in excluded}
    config = workspace.get("configuration_files", [])
    if not isinstance(config, list) or any(
            not isinstance(item, str) or Path(item).is_absolute() or ".." in Path(item).parts
            or any(c in item for c in "*?[]") or not (root / item).is_file()
            or not (root / item).resolve().is_relative_to(root) for item in config):
        raise ValueError("workspace.configuration_files requires exact relative file paths")
    settings = {Path(item) for item in config}
    sources, prompts, generated = set(), set(), set()
    def fail(error):
        raise error

    for parent, folders, files in os.walk(root, onerror=fail):
        # Another process may be running examples in a temporary copy.
        instance_dir = Path(parent).is_relative_to(root / "generated")
        folders[:] = [name for name in folders if name not in IGNORED_DIRS and Path(parent) / name not in excluded
                      and not (instance_dir and name.startswith(promptc.STAGING_PREFIX))]
        for filename in files:
            path = (Path(parent) / filename).relative_to(root)
            if (root / path).is_symlink() and not (root / path).resolve().is_relative_to(root):
                raise ValueError(f"Source outside workspace: {path}")
            if path.as_posix() in exports:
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

    prompt_hashes = {
        spec.relative_to("specs").as_posix().removesuffix(".prompt")
        if not spec.name.endswith(".section.prompt") else spec.as_posix():
        promptc.digest((root / spec).read_bytes())
        for spec in prompts if spec.parts[0] == "specs"
    }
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
            inputs = record.get("inputs", {})
            if not isinstance(inputs, dict):
                raise ValueError(f"Invalid lock inputs in {path}")
            if "file_prompts" in inputs:
                pins = inputs["file_prompts"]
                if (not isinstance(pins, dict) or source.as_posix() not in pins or
                        any(k not in prompt_hashes or prompt_hashes[k] != v for k, v in pins.items())):
                    raise ValueError(f"Stale file prompt for {source} in {path}")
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


def command(argv):
    cli = argparse.ArgumentParser(prog="promptc coverage", description=__doc__)
    cli.add_argument("workspace", nargs="?", default=".", help="workspace directory")
    cli.add_argument("--json", action="store_true", help="print the source-to-prompt mapping")
    cli.add_argument("--semantic", action="store_true", help="review Python source against resolved specifications")
    cli.add_argument("--strict", action="store_true", help="fail on semantic findings except unsupported analysis")
    cli.set_defaults(action="coverage")
    args = cli.parse_args(argv)
    if args.semantic:
        from promptc_workspace import report
        return report(args)
    if args.strict:
        cli.error("--strict requires --semantic")
    files = check_files(args.workspace)
    if args.json:
        print(json.dumps({k.as_posix(): v.as_posix() for k, v in files.items()}, sort_keys=True))
    else:
        print(f"Matched {len(files)} source files to {len(files)} prompts.")
