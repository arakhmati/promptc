"""Resolve a project from the source path. Build choices stay outside the syntax tree."""
from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import re
import sys
import tomllib

TARGETS = {"python": "Python", "rust": "Rust", "cpp": "C++", "c++": "C++"}
SLUG = {"Python": "python", "Rust": "rust", "C++": "cpp"}


def language(name):
    if not isinstance(name, str) or name.lower() not in TARGETS:
        raise ValueError(f"No backend for {name!r}. Available targets: python, rust, cpp")
    return TARGETS[name.lower()]


def legacy_targets(source):
    first = source.lstrip().partition("\n")[0]
    if not first.startswith("Language:"):
        return []
    names = [s.strip() for s in first.partition(":")[2].split(",")]
    if len(set(names)) != len(names) or any(t not in SLUG for t in names):
        raise ValueError("List each language once, choosing Python, Rust or C++")
    return names


@dataclass
class Project:
    root: Path
    config: dict | None
    name: str = ""
    instance: str = ""
    instance_hash: str = ""

    @classmethod
    def find(cls, source):
        for parent in source.resolve().parents:
            manifest = parent / "promptc.toml"
            if manifest.is_file():
                with manifest.open("rb") as file:
                    config = tomllib.load(file)
                if "workspace" not in config:
                    return cls(parent, config)
                owners = [name for name, item in config.get("projects", {}).items()
                          if source.stem in item["modules"]]
                if len(owners) != 1 or not re.fullmatch(r"[\w-]+", owners[0]):
                    raise ValueError(f"List {source.stem} in exactly one project in {manifest}")
                return cls(parent, config, owners[0])
        return cls(source.resolve().parent, None)

    def select_instance(self, name):
        if not self.name:
            raise ValueError("--instance requires a workspace in promptc.toml")
        if not isinstance(name, str) or not re.fullmatch(r"[\w-]+", name) or name == "all":
            raise ValueError(f"Invalid instance name {name!r}")
        path = self.root / "generated" / self.name / name / "instance.toml"
        if not path.is_file():
            raise ValueError(f"Unknown instance {self.name}/{name}. Expected {path}")
        data = path.read_bytes()
        config = tomllib.loads(data.decode("utf-8"))
        host = language(config.get("instance", {}).get("target"))
        bindings = config.get("bindings", {})
        if not isinstance(bindings, dict):
            raise ValueError("Expected a bindings table")
        for dep, spec in bindings.items():
            if (host != "Python" or not isinstance(spec, dict)
                    or spec.get("target") != "cpp" or spec.get("via") != "pybind11"):
                raise ValueError("Supported binding: Python host to C++ library via pybind11")
            if not isinstance(spec.get("prompt"), str) or not spec["prompt"].endswith(".prompt"):
                raise ValueError(f"Specify a binding prompt for {dep}")
        helpers = config.get("native", {})
        if not isinstance(helpers, dict):
            raise ValueError("Expected a native table keyed by C++ module")
        if helpers:
            from promptc_native_sources import validate
            used = set()
            for dep, spec in helpers.items():
                if dep not in bindings or dep not in self.config["projects"][self.name]["modules"]:
                    raise ValueError(f"Native sources require a bound C++ module in this project: {dep}")
                if config.get("targets", {}).get("cpp", {}).get("layout", "split") != "split":
                    raise ValueError("Native helpers require the split C++ layout")
                names = validate(spec)
                if not names or used.intersection(names):
                    raise ValueError("Give each native module its own source files")
                used.update(names)
        return replace(self, config=config, instance=name,
                       instance_hash=hashlib.sha256(data).hexdigest())

    def instances(self, requested, target, legacy):
        """Named instances may use the same host but different implementations."""
        if not self.name:
            if requested:
                raise ValueError("--instance requires a workspace in promptc.toml")
            return [(self, lang) for lang in self.selection(target, legacy)]
        if requested == "all" or target == "all":
            paths = sorted((self.root / "generated" / self.name).glob("*/instance.toml"))
            names = [p.parent.name for p in paths]
        else:
            default = self.config["workspace"].get("default", "python")
            names = [requested or (SLUG[language(target)] if target else default)]
        result = []
        for name in names:
            selected = self.select_instance(name)
            host = language(selected.config["instance"]["target"])
            if target and selected.config.get("bindings"):
                if target == "all":
                    continue
                raise ValueError(f"Choose the mixed instance with --instance {name}")
            if target and target != "all" and host != language(target):
                raise ValueError(f"{name} does not target {target}")
            result.append((selected, host))
        if not result:
            raise ValueError(f"No matching instances for {self.name}")
        return result

    def target_for(self, module, host):
        spec = (self.config or {}).get("bindings", {}).get(module)
        return language(spec["target"]) if spec else host

    def bindings(self, module, tree):
        configured = (self.config or {}).get("bindings", {})
        if module in configured:
            return {}
        for name in configured:
            if name not in tree.get("uses", []):
                raise ValueError(f"Instance {self.instance} binds {name}, which is missing from Uses")
        return configured

    def folder(self, base, target):
        return self.root / base / self.name / (self.instance or SLUG[target])

    def selection(self, requested, legacy):
        build = (self.config or {}).get("build", {})
        choices = build.get("targets", legacy or list(SLUG))
        if not isinstance(choices, list) or not choices:
            raise ValueError("build.targets must be a non-empty list")
        targets = [language(t) for t in choices]
        if len(set(targets)) != len(targets):
            raise ValueError("Duplicate build target")
        default = language(build.get("default", targets[0]))
        if default not in targets:
            raise ValueError("build.default must occur in build.targets")
        if requested == "all":
            return targets
        target = language(requested) if requested else default
        if legacy and self.config is None and target not in legacy:
            raise ValueError(f"Target {target} is not declared in Language")
        return [target]

    def options(self, target, tree):
        table = (self.config or {}).get("targets", {}).get(SLUG[target], {})
        if not isinstance(table, dict):
            raise ValueError(f"Expected a configuration table for {target}")
        key, default = {"C++": ("standard", "c++17"), "Rust": ("edition", "2021"),
                        "Python": ("version", "3.11")}[target]
        standard = str(table.get(key, default))
        if target == "Rust" and standard not in ("2018", "2021", "2024"):
            raise ValueError(f"Unsupported Rust edition {standard}")
        if target == "C++" and not re.fullmatch(r"c\+\+(17|20|23|26)", standard):
            raise ValueError(f"Unsupported C++ standard {standard}")
        if target == "Python" and not re.fullmatch(r"3\.\d+", standard):
            raise ValueError("Expected a Python version such as 3.12")
        options = {key: standard, "guidance": table.get("guidance", "")}
        if self.instance and target == "C++":
            options["layout"] = table.get("layout", "split")
            if options["layout"] not in ("split", "header-only"):
                raise ValueError("C++ layout must be split or header-only")
            if options["layout"] == "header-only" and tree.get("module") != "library":
                raise ValueError("Only C++ libraries can be header-only")
        requirements = tree.get("requires", [])
        if "capabilities" in table:
            missing = set(requirements).difference(table["capabilities"])
            if missing:
                raise ValueError(f"{target} lacks required capabilities: {', '.join(sorted(missing))}")
        for requirement in requirements:
            if requirement in table:
                options[requirement] = table[requirement]
        return options

    def dependency(self, source, name):
        sibling = source.with_name(name + ".prompt")
        if name == "stl" and not sibling.exists():
            local = self.root / "stl/stl.prompt"
            return local if local.exists() else Path(__file__).resolve().parent / "stl/stl.prompt"
        return sibling

    def paths(self, src, tree, target):
        suffix = {"Python": ".py", "Rust": ".rs",
                  "C++": ".hpp" if tree.get("module") == "library" else ".cpp"}[target]
        if target == "C++" and self.instance and self.options(target, tree)["layout"] == "split":
            suffix = ".cpp"
        if self.config is None:
            out = src.with_suffix(suffix)
            lock = src.with_suffix(".lock.json" if target == "Python" else suffix + ".lock.json")
            return out, lock, Path(out.name)
        # Keep the implementation modules of the STL out of the top-level
        # import path. In particular queue.py must not shadow Python's queue.
        relative = Path(src.with_suffix(suffix).name)
        if src.parent == self.root / "stl" and src.stem != "stl":
            relative = Path("_stl") / relative
        dest = self.folder("generated", target)
        return dest / relative, dest / relative.with_suffix(".lock.json"), relative


def check_python(options):
    version = tuple(map(int, options["version"].split(".")))
    if sys.version_info[:2] < version:
        raise ValueError(f"Use Python {options['version']} or newer for this target")
