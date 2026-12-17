"""Validate instance-local helpers and plan a C++ build without invoking tools."""

import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys


_SUFFIXES = {"c": (".c",), "assembly": (".S", ".s"), "cuda": (".cu",), "headers": (".h",)}


def validate(spec: dict) -> tuple[str, ...]:
    """Return all snapshot inputs in manifest order, independently of the host."""
    if not isinstance(spec, dict):
        raise ValueError("Expected a native sources table")
    files = []
    for key, value in spec.items():
        if key == "platform":
            if value != "linux-x86_64":
                raise ValueError("Supported native platform: linux-x86_64")
        elif key == "cuda_arch":
            if not isinstance(value, str) or not re.fullmatch(r"native|sm_[1-9][0-9]{1,2}[af]?", value):
                raise ValueError("Expected a CUDA architecture such as native or sm_90")
            if not spec.get("cuda"):
                raise ValueError("cuda_arch requires CUDA sources")
        elif key in _SUFFIXES:
            if not isinstance(value, list):
                raise ValueError(f"Expected a list of filenames for {key}")
            for name in value:
                if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", name)
                        or ".." in name or not name.endswith(_SUFFIXES[key])):
                    raise ValueError(f"Invalid {key} filename {name!r}")
                if name in files:
                    raise ValueError(f"Duplicate native source {name}")
                files.append(name)
        else:
            raise ValueError(f"Unknown native setting {key}")
    return tuple(files)


def _tool(variable, default):
    return shlex.split(os.getenv(variable, "")) or [default]


def build_commands(spec: dict, folder: Path, cpp_sources: list[Path], output: Path, *,
                   standard: str, includes=(), shared=False, archive=False) -> list[list[str]]:
    """Plan one compilation per translation unit and one final link or archive."""
    helpers = validate(spec)
    if shared and archive:
        raise ValueError("Choose either a shared library or an archive")
    if spec.get("assembly") or spec.get("platform"):
        if sys.platform != "linux" or platform.machine().lower() not in ("x86_64", "amd64"):
            raise ValueError("This instance requires Linux x86-64")

    sources = [*cpp_sources, *(folder / name for name in helpers if not name.endswith(".h"))]
    flags = ["-O2", "-fPIC", "-fvisibility=hidden"]
    include_flags = [f"-I{directory}" for directory in includes]
    commands, objects = [], []
    for index, source in enumerate(sources):
        obj = str(folder / f"{index}.{source.name}.o")
        if source.suffix == ".cu":
            cmd = [*_tool("NVCC", "nvcc"), "-std=c++17", "-O2",
                   "-Xcompiler=-fPIC", "-Xcompiler=-fvisibility=hidden"]
            if "cuda_arch" in spec:
                cmd.append(f"-arch={spec['cuda_arch']}")
        elif source.suffix in (".c", ".S", ".s"):
            cmd = [*_tool("CC", "cc"), *flags]
            if source.suffix == ".c":
                cmd.append("-std=c11")
        else:
            cmd = [*_tool("CXX", "c++"), f"-std={standard}", *flags, *include_flags]
        commands.append([*cmd, "-c", str(source), "-o", obj])
        objects.append(obj)

    if archive:
        commands.append([*_tool("AR", "ar"), "rcs", str(output), *objects])
    else:
        linker = _tool("NVCC", "nvcc") if spec.get("cuda") else _tool("CXX", "c++")
        if shared:
            linker.append("-shared")
        commands.append([*linker, *objects, "-o", str(output)])
    return commands


def execute(commands: list[list[str]]) -> None:
    """Run only when the user requests a native build or runtime test."""
    for command in commands:
        try:
            subprocess.run(command, check=True, timeout=180)
        except FileNotFoundError as exc:
            raise ValueError(f"Required native tool not found: {command[0]}") from exc
