"""Build inline browser engines from generated sources and explicit adapters."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

PYODIDE_INDEX = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/"
RUST_TARGET = "wasm32-unknown-unknown"


def _compile(runtime, source, adapter, directory, settings):
    output = directory / "engine.wasm"
    if runtime == "rust":
        compiler = os.environ.get("RUSTC", "rustc")
        hint = f"Install Rust and run rustup target add {RUST_TARGET} or set RUSTC."
        # The adapter is the crate root. Preserve module-level docs and inner attributes.
        shutil.copyfile(source, directory / source.name)
        bridge = directory / "bridge.rs"
        shutil.copyfile(adapter, bridge)
        edition = settings.get("edition", "2021")
        command = [compiler, f"--edition={edition}", "--crate-type=cdylib", "--target", RUST_TARGET,
                   "-Copt-level=s", "-Cpanic=abort", "-Cstrip=symbols", bridge]
    else:
        compiler = os.environ.get("ZIG", "zig")
        hint = "Install Zig 0.15.2 with WASI support or set ZIG to its executable."
        header = source.with_suffix(".hpp")
        if not header.is_file():
            raise ValueError(f"Missing C++ header for WebAssembly build: {header}")
        standard = settings.get("standard", "c++20")
        command = [compiler, "c++", "-target", "wasm32-wasi", "-mexec-model=reactor",
                   f"-std={standard}", "-fexceptions", "-Os", "-Wl,--strip-all", "-I", source.parent,
                   adapter, source]
    try:
        result = subprocess.run([*command, "-o", output], capture_output=True, text=True)
    except OSError as exc:
        raise ValueError(f"Cannot run {compiler} for {runtime} WebAssembly. {hint} {exc}") from exc
    if result.returncode or not output.is_file():
        detail = result.stderr.strip() or result.stdout.strip() or "No WebAssembly output."
        raise ValueError(f"{runtime} WebAssembly build failed. {hint}\n{detail}")
    return base64.b64encode(output.read_bytes()).decode("ascii")


def emit(runtime, source, adapter, outdir, settings=None):
    """Return the inline loader that publishes the selected engine as a promise."""
    source, adapter, outdir = Path(source), Path(adapter), Path(outdir)
    settings = settings or {}
    payload = {"runtime": runtime}
    if runtime == "python":
        index = settings.get("index_url", PYODIDE_INDEX)
        if not isinstance(index, str) or not index.strip():
            raise ValueError("Pyodide index_url must name a runtime directory")
        payload["index_url"] = index.rstrip("/") + "/"
        payload["source"] = source.read_text(encoding="utf-8") + "\n\n" + adapter.read_text(encoding="utf-8")
    elif runtime in ("rust", "cpp"):
        outdir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=outdir) as directory:
            payload["wasm"] = _compile(runtime, source, adapter, Path(directory), settings)
    else:
        raise ValueError(f"Unknown browser engine: {runtime}")
    loader = adapter.with_name("runtime.js").read_text(encoding="utf-8")
    marker = "/*PROMPTC_ENGINE*/"
    if loader.count(marker) != 1:
        raise ValueError(f"Browser loader needs one {marker} placeholder")
    # Source text in a Python string literal may contain an HTML script end tag.
    inline = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    return loader.replace(marker, inline)
