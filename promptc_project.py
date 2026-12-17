"""Resolve a project from the source path. Build choices stay outside the syntax tree."""
from dataclasses import dataclass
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

    @classmethod
    def find(cls, source):
        for parent in source.resolve().parents:
            manifest = parent / "promptc.toml"
            if manifest.is_file():
                with manifest.open("rb") as file:
                    return cls(parent, tomllib.load(file))
        return cls(source.resolve().parent, None)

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
        requirements = tree.get("requires", [])
        if "capabilities" in table:
            missing = set(requirements).difference(table["capabilities"])
            if missing:
                raise ValueError(f"{target} lacks required capabilities: {', '.join(sorted(missing))}")
        for requirement in requirements:
            if requirement in table:
                options[requirement] = table[requirement]
        return options

    def profile(self, profile, tree):
        if not profile:
            return {}
        if not re.fullmatch(r"[a-zA-Z][\w-]*", profile) or profile.lower() in TARGETS:
            raise ValueError("Invalid or reserved profile name")
        table = (self.config or {}).get("profiles", {}).get(profile)
        if not table or table.get("target") != "python":
            raise ValueError(f"Expected a Python host in profiles.{profile}")
        bindings = table.get("bindings", {})
        if not bindings:
            raise ValueError(f"No bindings in profiles.{profile}")
        for name, value in bindings.items():
            if name not in tree.get("uses", []):
                raise ValueError(f"Profile {profile} binds {name}, which is missing from Uses")
            if value != {"target": "cpp", "via": "pybind11"}:
                raise ValueError("Supported binding: Python host to C++ library via pybind11")
        return bindings

    def dependency(self, source, name):
        sibling = source.with_name(name + ".prompt")
        if name == "stl" and not sibling.exists():
            local = self.root / "stl/stl.prompt"
            return local if local.exists() else Path(__file__).resolve().parent / "stl/stl.prompt"
        return sibling

    def paths(self, src, tree, target, profile=None):
        suffix = {"Python": ".py", "Rust": ".rs",
                  "C++": ".hpp" if tree.get("module") == "library" else ".cpp"}[target]
        if self.config is None:
            out = src.with_suffix(suffix)
            lock = src.with_suffix(".lock.json" if target == "Python" else suffix + ".lock.json")
            return out, lock, Path(out.name)
        # Keep the implementation modules of the STL out of the top-level
        # import path. In particular queue.py must not shadow Python's queue.
        relative = Path(src.with_suffix(suffix).name)
        if src.parent == self.root / "stl" and src.stem != "stl":
            relative = Path("_stl") / relative
        dest = self.root / "generated"
        return (dest / SLUG[target] / relative,
                dest / (profile or SLUG[target]) / relative.with_suffix(".lock.json"), relative)


def check_python(options):
    version = tuple(map(int, options["version"].split(".")))
    if sys.version_info[:2] < version:
        raise ValueError(f"Use Python {options['version']} or newer for this target")
