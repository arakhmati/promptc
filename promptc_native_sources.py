"""Inspect native module contracts and plan object builds without invoking tools."""

import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys

from promptc_native_api import _NON_CODE


_SUFFIXES = {"c": ".c", "assembly": ".S", "cuda": ".cu", "rust": ".rs"}
_DEFAULTS = {
    "rust": {"edition": "2021"},
    "c": {"standard": "c11"},
    "assembly": {"arch": "x86_64", "abi": "sysv"},
    "cuda": {"standard": "c++17", "arch": "native"},
}
_IDENTIFIER = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")


def validate(spec: dict) -> tuple[str, ...]:
    """Return the source filenames in manifest order, independent of the host."""
    if not isinstance(spec, dict):
        raise ValueError("Expected module names and native language settings")
    files = []
    for name, settings in spec.items():
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise ValueError(f"Invalid native module name {name!r}")
        if not isinstance(settings, dict):
            raise ValueError(f"Expected language settings for {name}")
        lang = settings.get("language")
        if not isinstance(lang, str) or lang not in _SUFFIXES:
            raise ValueError(f"Unsupported native language {lang!r} for {name}")
        extra = settings.keys() - _DEFAULTS[lang].keys() - {"language", "guidance"}
        if extra:
            raise ValueError(f"Unknown {lang} setting for {name}: {next(iter(extra))}")
        if not isinstance(settings.get("guidance", ""), str):
            raise ValueError(f"Expected text guidance for {name}")
        options = _DEFAULTS[lang] | settings
        if lang == "c" and options["standard"] not in ("c99", "c11", "c17", "c23"):
            raise ValueError(f"Unsupported C standard for {name}")
        if lang == "assembly" and (options["arch"], options["abi"]) != ("x86_64", "sysv"):
            raise ValueError(f"Expected x86_64 architecture and sysv ABI for {name}")
        if lang == "rust" and options["edition"] not in ("2021", "2024"):
            raise ValueError("Native Rust requires edition 2021 or 2024")
        if lang == "cuda":
            if options["standard"] not in ("c++14", "c++17", "c++20"):
                raise ValueError(f"Unsupported CUDA C++ standard for {name}")
            arch = options["arch"]
            if not isinstance(arch, str) or not re.fullmatch(r"native|sm_[1-9][0-9]{1,2}[af]?", arch):
                raise ValueError(f"Expected CUDA architecture native or an sm_ target for {name}")
        files.append(name + _SUFFIXES[lang])
    return tuple(files)


def check_symbol(language: str, symbol: str, source: bytes, header: bytes, caller: bytes | None = None) -> None:
    """Diagnose missing links in an ordinary C ABI call, leaving type checks to the toolchain."""
    if language not in _SUFFIXES or not _IDENTIFIER.fullmatch(symbol):
        raise ValueError(f"Invalid {language} symbol {symbol!r}")

    def code(data):
        return _NON_CODE.sub(" ", data.decode("utf-8"))

    call = rf"\b{symbol}\s*\("
    signature = rf"\b(?!return\b)\w+(?:\s+|\s*[*&]\s*){call}[^;{{}}]*\)\s*(?:noexcept\s*)?"
    if not re.search(signature + ";", code(header)):
        raise ValueError(f"Missing declaration of {symbol} in the C header")
    if language == "rust":
        defined = re.search(rf"#\[\s*(?:unsafe\()?no_mangle\)?\s*\]\s*pub\s+(?:unsafe\s+)?extern\s+fn\s+{call}", code(source))
    elif language == "assembly":
        asm = re.sub(r"#[^\n]*", "", code(source))
        exported = re.search(rf"(?m)^\s*\.glob(?:l|al)\s+{symbol}\s*$", asm)
        defined = exported and re.search(rf"(?m)^\s*{symbol}\s*:", asm)
    else:
        defined = re.search(signature + r"\{", code(source))
    if not defined:
        raise ValueError(f"Missing definition of {symbol} in {language} source")
    if caller is None:
        return
    calls = re.sub(signature + r"[;{]", " ", code(caller))
    if not re.search(call, calls):
        raise ValueError(f"Missing call to {symbol} in C++ source")


def _tool(variable, default):
    return shlex.split(os.getenv(variable, "")) or [default]


def _object_command(name, settings, folder):
    lang = settings["language"]
    options = _DEFAULTS[lang] | settings
    if lang == "rust":
        cmd = [*_tool("RUSTC", "rustc"), "--crate-type=lib", "--emit=obj", "-Cpanic=abort",
               "-Crelocation-model=pic", "-O", "--edition=" + options["edition"]]
        return [*cmd, str(folder / (name + ".rs")), "-o", str(folder / (name + ".o"))]
    if lang == "cuda":
        cmd = [*_tool("NVCC", "nvcc"), f"-std={options['standard']}", f"-arch={options['arch']}",
               "-O2", "-Xcompiler=-fPIC", "-Xcompiler=-fvisibility=hidden"]
    else:
        cmd = [*_tool("CC", "cc"), "-O2", "-fPIC", "-fvisibility=hidden"]
        if lang == "c":
            cmd.append(f"-std={options['standard']}")
        else:
            if sys.platform != "linux" or platform.machine().lower() not in ("x86_64", "amd64"):
                raise ValueError("System V assembly in this instance requires Linux x86-64")
            cmd.extend(["-m64", f"-mabi={options['abi']}"])
    return [*cmd, "-c", str(folder / (name + _SUFFIXES[lang])), "-o", str(folder / (name + ".o"))]


def object_commands(spec: dict, folder: Path) -> list[list[str]]:
    """Plan compilation of one standalone module into its own object file."""
    if len(validate(spec)) != 1:
        raise ValueError("Expected exactly one native module")
    name, settings = next(iter(spec.items()))
    return [_object_command(name, settings, folder)]


def build_commands(spec: dict, folder: Path, cpp_sources: list[Path], output: Path, *,
                   standard: str, includes=(), shared=False, archive=False) -> list[list[str]]:
    """Plan all C++ and native modules followed by a link or archive step."""
    validate(spec)
    if shared and archive:
        raise ValueError("Choose either a shared library or an archive")
    flags = [f"-std={standard}", "-O2", "-fPIC", "-fvisibility=hidden"]
    flags.extend(f"-I{directory}" for directory in includes)
    commands = []
    for index, source in enumerate(cpp_sources):
        obj = str(folder / f"{index}.{source.name}.o")
        commands.append([*_tool("CXX", "c++"), *flags, "-c", str(source), "-o", obj])
    commands.extend(_object_command(name, settings, folder) for name, settings in spec.items())
    objects = [cmd[-1] for cmd in commands]
    if archive:
        commands.append([*_tool("AR", "ar"), "rcs", str(output), *objects])
    else:
        cuda = any(settings["language"] == "cuda" for settings in spec.values())
        linker = _tool("NVCC", "nvcc") if cuda else _tool("CXX", "c++")
        if shared:
            linker.append("-shared")
        commands.append([*linker, *objects, "-o", str(output)])
    return commands


def execute(commands: list[list[str]]) -> None:
    """Run only when the user requests a native build or runtime test."""
    for command in commands:
        try:
            subprocess.run(command, check=True, timeout=180, stderr=subprocess.PIPE)
        except FileNotFoundError as exc:
            raise ValueError(f"Required native tool not found: {command[0]}") from exc
