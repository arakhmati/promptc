"""Package an HTML entry point with one specified, locked simulation."""
import base64
import hashlib
import json
from pathlib import Path
import re
import tempfile
import tomllib

RUNTIMES = {"javascript": ("es-module", "JavaScript"), "rust": ("wasm", "Rust / WASM"),
            "cpp": ("wasm", "C++ / WASM"), "python": ("pyodide", "Python / Pyodide")}


def _module(source):
    data = base64.b64encode(source.read_bytes()).decode("ascii")
    return f'globalThis.promptcEngine = import("data:text/javascript;base64,{data}");'


def _render(sources, engine_js, label, scripts=()):
    html, script = (sources[k].read_text(encoding="utf-8") for k in ("html", "javascript"))
    tag = f'<script src="{sources["javascript"].name}"></script>'
    if html.count(tag) != 1:
        raise ValueError(f"Expected a single {tag} in the template")
    if "wgsl" in sources:
        slot = "/*" + sources["wgsl"].stem.upper() + "_SHADER*/"
        if script.count(slot) != 1:
            raise ValueError(f"Expected a single {slot} in the UI")
        script = script.replace(slot, sources["wgsl"].read_text(encoding="utf-8"))
    code = f"globalThis.promptcEngineLabel = {json.dumps(label)};\n" + engine_js
    code += "".join("\n;\n" + p.read_text(encoding="utf-8") for p in scripts)
    if "</script" in (code + script).lower():
        raise ValueError("Inline sources must escape closing script tags")
    return html.replace(tag, "<script>" + code + "</script><script>" + script + "</script>").encode()


def page(root, engine_js=None, label="JavaScript"):
    """Use the same assets and ES module as the default Tidelock browser instance."""
    folder = Path(root) / "generated/tidelock/web-javascript"
    config = tomllib.loads((folder / "instance.toml").read_text(encoding="utf-8"))
    if engine_js is None:
        engine_js = _module(folder.parent / "javascript/battle.js")
    return _render({k: Path(root) / v for k, v in config["sources"].items()}, engine_js, label)


def browser_instances(root, args):
    project = root.project
    if not project.name or project.private or not (args.instance or args.target in ("html", "htm")):
        return []
    folder = project.root / "generated" / project.name
    paths = sorted(folder.glob("*/instance.toml"))
    found = []
    for path in paths:
        if args.instance and args.instance not in ("all", path.parent.name):
            continue
        settings = tomllib.loads(path.read_text(encoding="utf-8")).get("instance", {})
        if settings.get("runtime") != "browser":
            continue
        if settings.get("entry") != root.path.stem:
            if args.instance == path.parent.name:
                raise ValueError(f"Select the {settings.get('entry')} entry prompt for {args.instance}")
            continue
        if args.instance or settings.get("default", False):
            found.append(path)
    if not args.instance and len(found) > 1:
        raise ValueError("Multiple default HTML instances. Select a named instance.")
    return found


def _relative(directory, value, suffix):
    if not isinstance(value, str) or not value.endswith(suffix):
        raise ValueError(f"Expected a workspace-relative {suffix} path")
    path = (directory / value).resolve()
    if not path.is_relative_to(directory) or not path.is_file():
        raise ValueError(f"Missing workspace input {value}")
    return path


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compose(root, manifest, args, collect=False):
    """A browser has a UI, a single direct engine edge and its own input snapshot."""
    import promptc
    import promptc_targets
    from promptc_plan import plan

    project = root.project
    directory = project.root
    config = tomllib.loads(manifest.read_text(encoding="utf-8"))
    name = manifest.parent.name
    if not re.fullmatch(r"[\w-]+", name):
        raise ValueError("Invalid browser instance name")
    sources = config.get("sources", {})
    if not isinstance(sources, dict) or not {"html", "javascript"} <= sources.keys() <= {"html", "javascript", "wgsl"}:
        raise ValueError("Use html, javascript and optional wgsl sources")
    assets = {key: _relative(directory, value, promptc_targets.profile(key)["extension"])
              for key, value in sources.items()}
    if not isinstance(config.get("scripts", []), list):
        raise ValueError("Expected a list of browser scripts")
    scripts = [_relative(directory, value, ".js") for value in config.get("scripts", [])]
    bindings = config.get("bindings", {})
    edges = bindings.get("javascript", {}) if isinstance(bindings, dict) else None
    if not isinstance(edges, dict) or set(bindings) != {"javascript"} or len(edges) != 1:
        raise ValueError("Bind one engine under [bindings.javascript]")
    module, edge = next(iter(edges.items()))
    if (module != root.path.stem and module not in root.deps) or not isinstance(edge, dict):
        raise ValueError(f"Browser engine {module} must be a direct dependency of {root.path.name}")
    dependency = root if module == root.path.stem else root.deps[module]
    selected = project.select_instance(edge.get("instance"))
    target = selected.language(selected.config["instance"].get("target"))
    runtime = selected.slug(target)
    if runtime not in RUNTIMES or edge.get("via") != RUNTIMES[runtime][0]:
        raise ValueError(f"Unsupported browser binding for {target}")
    source, lock, _ = selected.paths(dependency.path, dependency.tree, target)
    inputs = [manifest, root.path, *assets.values(), *scripts]
    adapter = None
    if runtime != "javascript":
        spec = _relative(directory, edge.get("prompt"), source.suffix + ".prompt")
        adapter = directory / promptc.file_specification(directory, spec)["source"]
        inputs.extend([adapter, adapter.with_name("runtime.js")])
    elif "prompt" in edge:
        raise ValueError("A directly imported ES module needs no wrapper")
    for path in inputs[2:]:
        spec = directory / "specs" / (path.relative_to(directory).as_posix() + ".prompt")
        document = promptc.file_specification(directory, spec)
        inputs.append(spec)
        inputs.extend(directory / p for p in document.get("dependencies", ()))
    edge_text = f"javascript -> {module} ({target}, {edge['via']}, {selected.instance})"
    if adapter:
        edge_text += " via " + edge["prompt"]
    if args.action in ("check", "bindings"):
        _render(assets, "", "", scripts)
        print(f"{project.name}/{name}  HTML -> {assets['javascript'].name}")
        for script in scripts:
            print(f"javascript -> {script.name} (script)")
        print(edge_text)
        if "wgsl" in assets:
            print(f"javascript -> {assets['wgsl'].name} (WebGPU)")
        return
    if args.action not in ("plan", "build", "verify", "snapshot", "sync", "test"):
        raise ValueError(f"{args.action} requires a source instance. Select {selected.instance} for {module}.")
    if args.action == "sync" or args.action == "build" and args.model:
        promptc.synchronize(dependency, selected, target, args)
    compilers = [Path(__file__)]
    if adapter:
        compilers.append(Path(__file__).with_name("promptc_web_engines.py"))
    snapshot = manifest.parent / "browser.snapshot.json"
    record = {"format": 1, "instance": name, "validation": "source-only",
              "entry": root.path.stem, "engine": module, "binding": edge,
              "engine_lock_sha256": _digest(lock) if lock.is_file() else None,
              "inputs": {p.relative_to(directory).as_posix(): _digest(p) for p in inputs},
              "packager": {p.name: _digest(p) for p in compilers}}
    current = snapshot.is_file() and json.loads(snapshot.read_bytes()) == record
    if args.action == "plan":
        rows = [step.describe() for step in plan(dependency, selected, target, args.model)]
        reuse = current and all(row["action"] == "reuse" for row in rows)
        rows.append(dict(module=root.path.stem, instance=name, target="HTML",
                         action="reuse" if reuse else "relink",
                         reason="unchanged inputs" if reuse else "browser sources or engine changed", functions=[]))
        if collect:
            return rows
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            for row in rows:
                print("{instance:12} {module:22} {target:10} {action:12} {reason}".format(**row))
        return
    promptc.build(dependency, "verify", target, {}, selected, args)
    _render(assets, "", "", scripts)
    if args.action in ("snapshot", "sync") or args.action == "build" and args.model:
        if not current:
            with tempfile.TemporaryDirectory(dir=snapshot.parent, prefix=promptc.STAGING_PREFIX) as tmp:
                promptc.publish(Path(tmp), {}, snapshot, record)
        if args.action != "build":
            print("Recorded browser inputs", snapshot)
            return
    elif not current:
        raise ValueError(f"Stale browser snapshot for {name}. Review inputs and run snapshot.")
    if args.action == "verify":
        print("Verified", snapshot, "(source-only)")
        return
    out = directory / "build" / project.name / name
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        if adapter is None:
            engine = _module(source)
        else:
            from promptc_web_engines import emit
            settings = {**config.get("settings", {}), **selected.options(target, dependency.tree)}
            engine = emit(runtime, source, adapter, stage, settings)
        data = _render(assets, engine, RUNTIMES[runtime][1], scripts)
        if args.action == "test":
            promptc.build(dependency, "test", target, {}, selected, args)
            print("Packaged", name, "and ran source engine tests. Browser execution requires Chromium.")
            return
        result = out / "index.html"
        promptc.publish(stage, {result: data}, out / "build.json", {
            "snapshot_sha256": _digest(snapshot), "output": result.name,
            "output_sha256": hashlib.sha256(data).hexdigest()})
        print("Built", result)
