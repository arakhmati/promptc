"""Resolve a project from the source path. Build choices stay outside the syntax tree."""
from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import re
import sys
import tomllib

import promptc_targets as targets
from promptc_targets import TARGETS, SLUG

PORTABLE = {"Python": "python", "Rust": "rust", "C++": "cpp"}
OBJECTS = {"C": "c", "Assembly": "assembly", "CUDA": "cuda"}
PRIVATE_ONLY = {"Assembly", "CUDA"}


def language(name, languages=None):
    if isinstance(name, str) and name.lower() in TARGETS and not languages:
        return TARGETS[name.lower()]
    return targets.profile(name, languages)["name"]


def workspace_languages(start):
    for directory in (start, *start.parents):
        path = directory / "promptc.toml"
        if path.is_file():
            return tomllib.loads(path.read_text(encoding="utf-8")).get("languages", {})
    return {}


def legacy_targets(source):
    first = source.lstrip().partition("\n")[0]
    if not first.startswith("Language:"):
        return []
    names = [s.strip() for s in first.partition(":")[2].split(",")]
    if len(set(names)) != len(names) or any(t not in PORTABLE for t in names):
        raise ValueError("List each language once, choosing Python, Rust or C++")
    return names


@dataclass
class Project:
    root: Path
    config: dict | None
    name: str = ""
    instance: str = ""
    instance_hash: str = ""
    module: str = ""
    private: bool = False
    packages: dict | None = None
    languages: dict | None = None

    def language(self, name):
        return language(name, self.languages)

    def slug(self, target):
        return SLUG[target] if target in SLUG else targets.profile(target, self.languages)["slug"]

    @classmethod
    def find(cls, source):
        for parent in source.resolve().parents:
            manifest = parent / "promptc.toml"
            if manifest.is_file():
                with manifest.open("rb") as file:
                    config = tomllib.load(file)
                if "workspace" not in config:
                    return cls(parent, config, languages=config.get("languages"))
                owners = [name for name, item in config.get("projects", {}).items()
                          if source.stem in item["modules"] + item.get("private", [])]
                if len(owners) != 1 or not re.fullmatch(r"[\w-]+", owners[0]):
                    raise ValueError(f"List {source.stem} in exactly one project in {manifest}")
                name = owners[0]
                return cls(parent, config, name, module=source.stem, languages=config.get("languages"),
                           private=source.stem in config["projects"][name].get("private", []))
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
        selected = replace(self, config=config, instance=name, packages=self.package_specs(),
                           instance_hash=hashlib.sha256(data).hexdigest())
        selected._validate_graph(self.config["projects"][self.name])
        return selected

    def _validate_graph(self, project):
        """Each edge is owned by the immediate caller. A host need only import its direct API."""
        config = self.config
        settings = config.get("instance", {})
        modules = config.get("modules", {})
        edges = config.get("bindings", {})
        targets = config.get("targets", {})
        if not all(isinstance(t, dict) for t in (settings, modules, edges, targets)):
            raise ValueError("Expected instance, modules, targets and bindings tables")
        if "native" in config:
            raise ValueError("Use modules and caller-scoped bindings for native languages")
        if not modules:
            if edges or self.language(settings.get("target")) in PRIVATE_ONLY:
                raise ValueError("Use [modules] and an entry module for a mixed instance")
            return
        entry = settings.get("entry")
        if entry not in project["modules"] or entry not in modules:
            raise ValueError("Choose a declared entry module for this instance")
        if "target" in settings:
            raise ValueError("An entry module already specifies the host language")
        private = set(project.get("private", []))
        if not set(project["modules"]) <= modules.keys() <= set(project["modules"]) | private:
            raise ValueError("Module names must match the workspace project")
        if not edges.keys() <= modules.keys():
            raise ValueError("Unknown binding caller")
        for module, slug in modules.items():
            lang = self.language(slug)
            if lang != "Rust" and (module in private) != (lang in OBJECTS):
                raise ValueError(f"Declare C, assembly and CUDA modules as private: {module}")
            if lang in OBJECTS:
                self.options(lang, {})
        from collections import Counter
        incoming = Counter()
        for caller, group in edges.items():
            if not isinstance(group, dict):
                raise ValueError(f"Expected bindings for {caller}")
            for dep, link in group.items():
                if dep not in modules or not isinstance(link, dict):
                    raise ValueError(f"Unknown or invalid binding {caller} -> {dep}")
                src, dest = self.language(modules[caller]), self.language(modules[dep])
                if (src, dest) == ("Python", "C++") and link.get("via") == "pybind11":
                    if set(link) != {"via", "prompt"} or not isinstance(link["prompt"], str) or not link["prompt"].endswith(".prompt"):
                        raise ValueError(f"Specify a binding prompt for {dep}")
                elif src == "C++" and dep in private and link.get("via") == "c-abi":
                    if set(link) != {"via", "symbol"} or not re.fullmatch(r"[A-Za-z_]\w*", str(link["symbol"])):
                        raise ValueError(f"Specify a C ABI symbol for {dep}")
                    if targets.get("cpp", {}).get("layout", "split") != "split":
                        raise ValueError("A C ABI caller requires split C++ files")
                else:
                    raise ValueError(f"Unsupported binding {caller} ({src}) -> {dep} ({dest})")
                incoming[dep] += 1
        for module in modules.keys() & private:
            if incoming[module] != 1:
                raise ValueError(f"Expected one C++ caller for {module}")
        for name in modules:
            if name != entry and self.language(modules[name]) != self.language(modules[entry]) and not incoming[name]:
                raise ValueError(f"No binding for {name}")

    def instances(self, requested, target, legacy):
        """Select by instance name or resolve a private module's language directly."""
        if not self.name:
            if requested or (target and target != "all" and self.language(target) in PRIVATE_ONLY):
                raise ValueError("Native module targets and --instance require a workspace")
            return [(self, lang) for lang in self.selection(target, legacy)]
        if requested == "all" or target == "all" or (self.private and not requested):
            paths = sorted((self.root / "generated" / self.name).glob("*/instance.toml"))
            names = [p.parent.name for p in paths
                     if tomllib.loads(p.read_text(encoding="utf-8")).get("instance", {}).get("runtime") != "browser"]
        elif not requested and target and self.language(target) in PRIVATE_ONLY:
            raise ValueError(f"No {target} implementation for {self.module}")
        else:
            default = self.config["projects"][self.name].get(
                "default", self.config["workspace"].get("default", "python"))
            names = [requested or (self.slug(self.language(target)) if target else default)]
        result = []
        for name in names:
            selected = self.select_instance(name)
            config = selected.config
            if self.private and self.module not in config.get("modules", {}):
                continue
            settings = config["instance"]
            host = selected.target_for(settings.get("entry"), settings.get("target"))
            if not self.private and target and config.get("modules"):
                if target == "all":
                    continue
                raise ValueError(f"Choose the mixed instance with --instance {name}")
            if target and target != "all" and selected.target_for(self.module, host) != self.language(target):
                continue
            result.append((selected, host))
        if not result:
            raise ValueError(f"No matching instances for {self.name}/{self.module}")
        if len(result) > 1 and requested != "all" and target != "all":
            raise ValueError("Multiple matching instances. Select one with --instance")
        return result

    def target_for(self, module, host):
        slug = (self.config or {}).get("modules", {}).get(module, host)
        return self.language(slug)

    def edges(self, caller):
        return (self.config or {}).get("bindings", {}).get(caller, {})

    def bindings(self, module, tree):
        result = {}
        for name, spec in self.edges(module).items():
            if spec["via"] == "pybind11":
                if name not in tree.get("uses", []):
                    raise ValueError(f"Instance {self.instance} binds {name}, which is missing from Uses")
                result[name] = spec
        for name in tree.get("uses", []):
            if name in (self.config or {}).get("modules", {}):
                if self.target_for(name, None) != self.target_for(module, None) and name not in result:
                    raise ValueError(f"No public binding for {module} -> {name}")
        return result

    def is_native(self, name):
        return any(group.get(name, {}).get("via") == "c-abi"
                   for group in (self.config or {}).get("bindings", {}).values())

    def object_options(self, name):
        target = self.target_for(name, None)
        options = self.options(target, {})
        if target == "Rust":
            from promptc_native_sources import validate
            options = {"language": "rust", **options}
            validate({name: options})
        return options

    def native_targets(self, caller):
        return {name: self.object_options(name)
                for name, edge in self.edges(caller).items() if edge["via"] == "c-abi"}

    def native_caller(self, name):
        for owner, edges in self.config.get("bindings", {}).items():
            if name in edges and edges[name]["via"] == "c-abi":
                return owner, edges[name]["symbol"]
        raise ValueError(f"No C ABI binding for {name}")

    def folder(self, base, target):
        return self.root / base / self.name / (self.instance or self.slug(target))

    def selection(self, requested, legacy):
        build = (self.config or {}).get("build", {})
        choices = build.get("targets", legacy or list(PORTABLE))
        if not isinstance(choices, list) or not choices:
            raise ValueError("build.targets must be a non-empty list")
        targets = [self.language(t) for t in choices]
        if len(set(targets)) != len(targets):
            raise ValueError("Duplicate build target")
        default = self.language(build.get("default", targets[0]))
        if default not in targets:
            raise ValueError("build.default must occur in build.targets")
        if requested == "all":
            return targets
        target = self.language(requested) if requested else default
        if legacy and self.config is None and target not in legacy:
            raise ValueError(f"Target {target} is not declared in Language")
        return [target]

    def options(self, target, tree):
        table = (self.config or {}).get("targets", {}).get(self.slug(target), {})
        if not isinstance(table, dict):
            raise ValueError(f"Expected a configuration table for {target}")
        if target in PRIVATE_ONLY or target == "C" and (self.config or {}).get("modules"):
            from promptc_native_sources import validate
            if "language" in table:
                raise ValueError("Set the implementation language in modules")
            options = {"language": self.slug(target), **table}
            validate({"module": options})
            return options
        if target not in PORTABLE:
            options = targets.profile(target, self.languages, table)
            if options["capabilities"] is not None:
                missing = set(tree.get("requires", ())).difference(options["capabilities"])
                if missing:
                    raise ValueError(f"{target} lacks required capabilities: {', '.join(sorted(missing))}")
            return options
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

    def package_specs(self):
        return self.packages if self.packages is not None else (self.config or {}).get("dependencies", {})

    def is_package(self, name):
        return name in self.package_specs()

    def dependency(self, source, name):
        sibling = source.with_name(name + ".prompt")
        if self.is_package(name):
            if sibling.exists():
                raise ValueError(f"Package {name} conflicts with a sibling module")
            from promptc_packages import package_source
            return package_source(self, name)
        if name == "stl" and not sibling.exists():
            local = self.root / "stl/stl.prompt"
            return local if local.exists() else Path(__file__).resolve().parent / "stl/stl.prompt"
        return sibling

    def paths(self, src, tree, target):
        suffix = {"Python": ".py", "Rust": ".rs", "C": ".c", "Assembly": ".S", "CUDA": ".cu",
                  "C++": ".hpp" if tree.get("module") == "library" else ".cpp"}.get(target)
        if suffix is None:
            suffix = self.options(target, tree)["extension"]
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
