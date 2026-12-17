"""Run python3 check_all.py to check all published examples and the standard library."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import promptc


ROOT = Path(__file__).resolve().parent
LANGUAGES = {"Python", "Rust", "C++"}
RELAY = ROOT / "examples" / "relay" / "relay.prompt"
PYTHON = [sys.executable, "-B"]


def driver(action, src):
    subprocess.run([*PYTHON, ROOT / "promptc.py", action, src, "--target", "all"],
                   cwd=ROOT, check=True)


def check_prompt(src):
    print(f"Checking {src.relative_to(ROOT)}", flush=True)
    tree = promptc.parse(src.read_text(encoding="utf-8"))
    if set(tree.get("targets", [])) != LANGUAGES:
        raise ValueError(f"{src} must declare Python, Rust and C++")
    snapshot = src.with_suffix(".ast.json")
    saved = json.loads(snapshot.read_bytes())
    if json.dumps(saved, sort_keys=True) != json.dumps(tree, sort_keys=True):
        raise ValueError(f"Stale AST in {snapshot}. Refresh with promptc.py ast {src}")
    driver("verify", src)
    driver("test", src)
    return promptc.example_count(tree)


def check_relay():
    driver("build", RELAY)
    build = RELAY.parent / "build"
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


def main():
    tests = unittest.defaultTestLoader.discover(str(ROOT))
    result = unittest.TextTestRunner().run(tests)
    if not result.wasSuccessful():
        sys.exit(1)
    sources = []
    for folder in ("stl", "examples"):
        found = sorted((ROOT / folder).rglob("*.prompt"))
        if not found:
            raise ValueError(f"No .prompt files found in {folder}/")
        sources.extend(found)
    cases = sum(check_prompt(src) for src in sources)
    check_relay()
    print(f"Checked {len(sources)} prompts, {len(sources) * len(LANGUAGES)} snapshots "
          f"and {cases} examples across {len(LANGUAGES)} languages "
          f"({cases * len(LANGUAGES)} example runs).")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
