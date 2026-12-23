"""Create projects and consume pinned, single-module libraries without running install scripts."""
import argparse
import ast
from contextlib import redirect_stdout
import hashlib
import json
import keyword
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib

from promptc_api import check_python_api, public_names, python_public_module
from promptc_language import contract_parts, surface
from promptc_project import Project, PRIVATE_ONLY, workspace_languages
import promptc_targets as targets


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _json(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def _name(value):
    if not re.fullmatch(r"[a-zA-Z_]\w*", value) or keyword.iskeyword(value):
        raise ValueError(f"Expected a module name, got {value!r}")
    return value


def _manifest(start):
    for folder in [start, *start.parents]:
        path = folder / "promptc.toml"
        if path.is_file():
            return path


def _inside(root, relative):
    if not isinstance(relative, str) or Path(relative).is_absolute():
        raise ValueError(f"Expected a relative package file, got {relative!r}")
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()) or ".." in path.parts:
        raise ValueError(f"File outside the package: {relative}")
    return path


def default_source(start):
    manifest = _manifest(start.resolve())
    if manifest:
        entry = tomllib.loads(manifest.read_text(encoding="utf-8")).get("project", {}).get("entry")
        if entry:
            return _inside(manifest.parent, entry)


def _new(destination, library):
    import promptc
    destination = destination.absolute()
    name = _name(destination.name)
    if destination.exists():
        raise ValueError(f"Destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    prompt = ("Module: library\n" if library else "") + f"""Package: {name}

Public Pure Function double:
  Inputs:
    value: integer
  Returns: integer
  Behavior:
    Return twice the input.
  Examples:
    Given:
      value: 21
    Expect:
      result: 42
"""
    code = "def double(value):\n    return value * 2\n"
    if not library:
        prompt += """
Public Function main:
  Inputs:
  Returns: none
  Behavior:
    Print double(21) on one line when invoked as a program.
"""
        code += """


def main():
    print(double(21))


if __name__ == "__main__":
    main()
"""

    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        root = Path(temp) / name
        src = root / "src" / f"{name}.prompt"
        out = Path("generated") / name / "python" / f"{name}.py"
        spec = root / "specs" / (out.as_posix() + ".prompt")
        for path in (src, spec, root / out):
            path.parent.mkdir(parents=True, exist_ok=True)
        (root / "promptc.toml").write_text(f"""[project]
name = "{name}"
version = "0.1.0"
entry = "src/{name}.prompt"

[workspace]
default = "python"

[projects.{name}]
modules = ["{name}"]
""", encoding="utf-8")
        (root / ".gitignore").write_text("build/\n__pycache__/\n", encoding="utf-8")
        (root / out.parent / "instance.toml").write_text('[instance]\ntarget = "python"\n', encoding="utf-8")
        src.write_text(prompt, encoding="utf-8")
        spec.write_text(f"""Source: {out.as_posix()}
  Behavior:
    Implement src/{name}.prompt using the Python standard library.
    Keep imports free of side effects and preserve the declared interface.
  Examples:
    Given:
      value: 21
    Expect:
      result: 42
""", encoding="utf-8")
        (root / out).write_text(code, encoding="utf-8")
        test = src.with_suffix(".test.prompt")
        bench = src.with_suffix(".bench.prompt")
        test.write_text(f"""Tests: {name}.double
Seed: 42
Trials: 32
Reference: {name}.reference.py

Property "Double integers":
  For any:
    value: integer(-1000, 1000)
  Expect:
    result == value * 2
""", encoding="utf-8")
        bench.write_text(f"""Benchmark: {name}.double
  Inputs:
    value: 21
  Performance:
    warmup: 3
    repeats: 25
""", encoding="utf-8")
        reference = src.with_suffix(".reference.py")
        reference_spec = root / "specs/src" / (reference.name + ".prompt")
        reference_spec.parent.mkdir()
        reference_spec.write_text(f"""Script: src/{reference.name}
  Behavior:
    Implement the independent reference for double using addition.
  Examples:
    Given:
      value: 21
    Expect:
      result: 42
""", encoding="utf-8")
        reference.write_text("def double(value):\n    return value + value\n", encoding="utf-8")
        for extra in (test, bench):
            extra.with_suffix(".ast.json").write_bytes(_json(promptc.parse(extra.read_text(encoding="utf-8"))))
        mod = promptc.load_module(src)
        src.with_suffix(".ast.json").write_bytes(_json(mod.tree))
        # Report the final destination only, never the temporary staging path.
        with redirect_stdout(None):
            promptc.build(mod, "snapshot", "Python", {}, mod.project.select_instance("python"), argparse.Namespace())
        root.rename(destination)
    print("Created", destination)


def _source_spec(name, spec):
    _name(name)
    if isinstance(spec, str):
        # A version alone selects the correspondingly named local library.
        spec = {"path": f"packages/{name}", "version": spec}
    if not isinstance(spec, dict) or not all(isinstance(v, str) and v for v in spec.values()):
        raise ValueError(f"Expected a package declaration for {name}")
    if len(spec.keys() & {"path", "git"}) != 1 or spec.keys() - {"path", "git", "rev", "version"}:
        raise ValueError(f"Specify one path or git location for {name}")
    if "rev" in spec and "git" not in spec:
        raise ValueError("Only Git packages take a revision")
    return spec


def _git(root, name, spec, rev):
    """Materialize an immutable Git tree. Never execute checkout filters or repository scripts."""
    if not re.fullmatch(r"[\w.][\w./-]*", rev):
        raise ValueError(f"Invalid Git revision {rev!r}")
    url = spec["git"]
    if url.startswith("-") or "::" in url:
        raise ValueError(f"Invalid Git location for {name}")
    if not re.match(r"^(https|ssh|file)://|^git@[^:]+:", url):
        url = str((root / url).resolve())
    cache = root / "build" / ".promptc" / name
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as temporary:
        folder = Path(temporary)

        def git(*args):
            return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True,
                                  env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=120).stdout

        git("init", "-q")
        git("fetch", "-q", "--depth=1", "--no-tags", "--", url, rev)
        sha = git("rev-parse", "--verify", "FETCH_HEAD^{commit}").decode().strip()
        target = cache / sha
        if not target.exists():
            git("archive", "--format=tar", "--output=package.tar", sha)
            with tarfile.open(folder / "package.tar") as archive:
                for item in archive:
                    if not (item.isdir() or item.isfile()):
                        raise ValueError(f"Unsupported package archive member {item.name}")
                    archive.extract(item, folder / "files", filter="data")
            (folder / "files").rename(target)
    return target, sha


def _version(value, requirement):
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise ValueError("Package version must be major.minor.patch")
    if requirement and (not re.fullmatch(r"\d+(?:\.\d+){0,2}", requirement)
                        or (value != requirement and not value.startswith(requirement + "."))):
        raise ValueError(f"Package version {value} does not match {requirement}")


def _implementation(root, name, instance):
    """Collect the precise inputs to one package variant, including file-level prompts."""
    import promptc
    config = tomllib.loads(_inside(root, str(instance.relative_to(root))).read_text(encoding="utf-8"))
    profile = targets.profile(config["instance"]["target"], workspace_languages(root))
    target = profile["name"]
    files = [instance]
    prebuilt = config.get("precompiled")
    if prebuilt is not None:
        if target != "Python" or not isinstance(prebuilt, dict) or set(prebuilt) != {"library", "prompt"}:
            raise ValueError("Use a Python instance with a precompiled library and binding prompt")
        files += [_inside(root, prebuilt[key]) for key in ("library", "prompt")]
    else:
        if target in PRIVATE_ONLY:
            raise ValueError(f"Unsupported package implementation {target}")
        split = config.get("targets", {}).get("cpp", {}).get("layout", "split") == "split"
        extensions = {"Python": [".py"], "Rust": [".rs"], "C++": [".cpp", ".hpp"] if split else [".hpp"]}
        for ext in extensions.get(target, [profile["extension"]]):
            path = instance.with_name(name + ext)
            spec = _inside(root, "specs/" + path.relative_to(root).as_posix() + ".prompt")
            promptc.file_specification(root, spec)
            files += [path, spec]
        strategy = root / "src" / f"{name}.{profile['slug']}.prompt"
        if strategy.is_file():
            files.append(strategy)
    paths = [p.relative_to(root).as_posix() for p in files]
    return {"target": target, "files": {p: _digest(_inside(root, p).read_bytes()) for p in paths}}


def _inspect(root, name, spec):
    import promptc
    manifest = _inside(root, "promptc.toml").read_bytes()
    project = tomllib.loads(manifest.decode())["project"]
    if project["name"] != name:
        raise ValueError(f"Expected package {name}, found {project['name']}")
    version = project["version"]
    _version(version, spec.get("version"))
    source = _inside(root, project["entry"])
    if source.name != name + ".prompt":
        raise ValueError(f"Package entry must be {name}.prompt")
    raw = source.read_bytes()
    tree = promptc.parse(raw.decode())
    if tree.get("module") != "library" or tree.get("uses"):
        raise ValueError(f"Package {name} needs a standalone Module: library entry")
    api = contract_parts(surface(tree))[0]
    variants = {p.parent.name: _implementation(root, name, p)
                for p in sorted((root / "generated" / name).glob("*/instance.toml"))}
    if not variants:
        raise ValueError(f"No implementations for {name}")
    return {"source": spec, "version": version, "manifest_sha256": _digest(manifest),
            "entry": project["entry"], "contract_sha256": _digest(raw), "api_sha256": _digest(_json(api)),
            "implementations": variants}


def _locked(root):
    path = root / "promptc.lock"
    if not path.exists():
        return {}
    data = json.loads(path.read_bytes())
    if data.get("format") != 1 or not isinstance(data.get("packages"), dict):
        raise ValueError(f"Unsupported package lock at {path}")
    return data["packages"]


def _resolve(root, name, declared, old, action):
    spec = _source_spec(name, declared)
    pin = old.get(name, {})
    update = action == "lock" or (action == "add" and not pin)
    if not update and spec != pin.get("source"):
        raise ValueError(f"Unlocked package {name}. Run promptc lock")
    if "git" in spec:
        rev = spec.get("rev", "HEAD") if update else pin["commit"]
        if not update and not re.fullmatch(r"[0-9a-f]{40,64}", rev):
            raise ValueError(f"Invalid pinned commit for {name}")
        location = root / "build" / ".promptc" / name / rev
        if update or (action == "install" and not location.exists()):
            location, rev = _git(root, name, spec, rev)
        if not location.exists():
            raise ValueError(f"Missing Git checkout for {name}. Run promptc install")
    else:
        location = (root / spec["path"]).resolve()
    record = _inspect(location, name, spec)
    if "git" in spec:
        record["commit"] = rev
    if not update and record != pin:
        raise ValueError(f"Package {name} differs from promptc.lock. Review it and run promptc lock")
    if pin.get("version") == record["version"] and pin["api_sha256"] != record["api_sha256"]:
        raise ValueError(f"Public API of {name} changed. Update its package version")
    return location, record


def _resolve_used(project, name):
    return _resolve(project.root, name, project.package_specs()[name], _locked(project.root), "read")


def package_source(project, name):
    location, pin = _resolve_used(project, name)
    return location / pin["entry"]


def _selected(project, name, target):
    location, record = _resolve_used(project, name)
    overrides = (project.config or {}).get("dependencies", {}) if project.instance else {}
    key = overrides.get(name, project.slug(target))
    options = record["implementations"]
    if not isinstance(key, str) or key not in options or options[key]["target"] != target:
        raise ValueError(f"No {target} implementation {key!r} for package {name}")
    fields = ("version", "api_sha256", "contract_sha256", "commit")
    pin = {k: record[k] for k in fields if k in record}
    return location, {**pin, "instance": key, **options[key]}


def package_inputs(project, tree, target):
    return {name: _selected(project, name, target)[1] for name in tree.get("uses", ()) if project.is_package(name)}


def _bridge(root, name, tree, config):
    """Build a scalar ctypes adapter using an explicit allowlist. Never load code during resolution."""
    from promptc_bindings import parse_binding
    spec = parse_binding(_inside(root, config["prompt"]).read_text(encoding="utf-8"))
    functions = spec.get("functions", {})
    if (spec["binding"] != name or set(functions) != public_names(tree)
            or any(k != v for k, v in functions.items()) or spec.get("classes") or spec.get("constants")
            or spec["arguments"] != "named" or tree.get("defaults")):
        raise ValueError(f"Bind each public function of {name} by name with no aliases or defaults")
    ctypes = {"integer": "c_int64", "real": "c_double", "float64": "c_double", "float32": "c_float",
              "boolean": "c_bool", **{t + str(n): "c_" + t + str(n) for t in ("int", "uint") for n in (8, 16, 32, 64)}}
    library = _inside(root, config["library"])
    filename = "_promptc_" + name + "_" + library.name
    lines = ["import ctypes as _ct", "from pathlib import Path as _Path",
             f"_path = str(_Path(__file__).with_name({filename!r}))"]
    for symbol in functions:
        fn = tree["functions"].get(symbol)
        if not fn or fn.get("parameters") or set(fn["inputs"].values()) - ctypes.keys() or (
                fn["returns"] != "none" and fn["returns"] not in ctypes):
            raise ValueError(f"Expected a scalar C signature for {name}.{symbol}")
        keys = ", ".join(fn["inputs"])
        args = ", ".join("_ct." + ctypes[t] for t in fn["inputs"].values())
        result = "None" if fn["returns"] == "none" else "_ct." + ctypes[fn["returns"]]
        loader = "CDLL" if symbol in spec["release_gil"] else "PyDLL"
        lines.extend([f"_fn_{symbol} = _ct.{loader}(_path).{symbol}",
                      f"_fn_{symbol}.argtypes = [{args}]", f"_fn_{symbol}.restype = {result}",
                      f"def {symbol}({keys}):", f"    return _fn_{symbol}({keys})"])
    return ("\n".join(lines) + "\n").encode(), ((filename, library.read_bytes()),)


def external_dependency(project, name, dep, target):
    if not project.is_package(name):
        return None
    import promptc
    root, pin = _selected(project, name, target)
    folder = root / "generated" / name / pin["instance"]
    config = tomllib.loads((folder / "instance.toml").read_text(encoding="utf-8"))
    tree = surface(dep.api)
    header = None
    native = ()
    if "precompiled" in config:
        code, native = _bridge(root, name, tree, config["precompiled"])
        output = Path(name + ".py")
    else:
        selected = dep.project.select_instance(pin["instance"])
        path, _, output = selected.paths(dep.path, dep.tree, target)
        code = path.read_bytes()
        if target == "Python":
            promptc.check(code, dep.tree, path.name)
            check_python_api(ast.parse(code), dep.tree, {}, path.name)
        elif target not in ("Rust", "C++"):
            targets.check_source(code, dep.tree, selected.options(target, dep.tree), path.name)
        else:
            from promptc_native_api import check_native
            if path.suffix == ".cpp":
                header = path.with_suffix(".hpp").read_bytes()
            check_native(code, tree, {}, target, path.name, header=header)
    if target == "Python":
        code = python_public_module(code, tree)
    return promptc._Dependency(tree, output, code, _digest(_json(pin)), target, header, native)


def _add(root, args, original):
    path = args.path
    if not path and not args.git:
        if len(Path(args.name).parts) > 1 or Path(args.name).is_absolute():
            path = Path(args.name)
            args.name = path.resolve().name
        else:
            path = root / "packages" / args.name
            if not path.exists():
                path = root.parent / args.name
    name = _name(args.name)
    if name in tomllib.loads(original).get("dependencies", {}):
        raise ValueError(f"Already declared: {name}. Edit promptc.toml and run promptc lock")
    if (root / "src" / f"{name}.prompt").exists():
        raise ValueError(f"Package {name} conflicts with a sibling module")
    if args.git:
        location = args.git
        if Path(location).is_dir():
            location = os.path.relpath(location, root)
        spec = {"git": location}
    else:
        spec = {"path": os.path.relpath(path, root)}
    if args.rev:
        spec["rev"] = args.rev
    if args.version:
        spec["version"] = args.version
    entries = "".join(f"{k} = {json.dumps(v)}\n" for k, v in spec.items())
    return original.rstrip() + f"\n\n[dependencies.{name}]\n" + entries


def package_command(argv):
    if not argv or argv[0] not in ("new", "add", "install", "lock"):
        return False
    action = argv[0]
    parser = argparse.ArgumentParser(prog="promptc " + action)
    if action == "new":
        parser.add_argument("destination", type=Path)
        parser.add_argument("--library", action="store_true")
        args = parser.parse_args(argv[1:])
        _new(args.destination, args.library)
        return True

    if action == "add":
        parser.add_argument("name")
        choice = parser.add_mutually_exclusive_group()
        choice.add_argument("--path", type=Path)
        choice.add_argument("--git")
        parser.add_argument("--rev")
        parser.add_argument("--version")
    args = parser.parse_args(argv[1:])
    manifest = _manifest(Path.cwd())
    if not manifest:
        raise ValueError("No promptc.toml found. Start a project with promptc new")
    root = manifest.parent
    original = manifest.read_bytes()
    content = original.decode()
    if action == "add":
        content = _add(root, args, content)
    declared = tomllib.loads(content).get("dependencies", {})
    old = _locked(root)
    if action == "install" and set(old) != set(declared):
        raise ValueError("Dependency list differs from promptc.lock. Run promptc lock")
    pins = {}
    for name, spec in sorted(declared.items()):
        _, pin = _resolve(root, name, spec, old, action)
        pins[name] = pin
        print(name, pin["version"], pin.get("commit", pin["api_sha256"]))
    if action != "install":
        with tempfile.TemporaryDirectory(dir=root) as temp:
            staging = Path(temp)
            lock = staging / "promptc.lock"
            lock.write_bytes(_json({"format": 1, "packages": pins}))
            if action == "add":
                updated = staging / manifest.name
                updated.write_bytes(content.encode())
                updated.replace(manifest)
            try:
                lock.replace(root / lock.name)
            except OSError:
                if action == "add":
                    manifest.write_bytes(original)
                raise
    return True
