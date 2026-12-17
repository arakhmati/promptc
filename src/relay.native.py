"""Run Relay's embedded examples and verify the entire exported game graph."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


def run(exe, tree):
    tests = unittest.TestCase()
    count = 0
    for name, fn in tree["functions"].items():
        for case in fn["examples"]:
            given = case["given"]
            rows = "/".join(given.get("room", given)["rows"])
            if name == "compile_room":
                args = ["--compile", rows]
            elif name == "replay":
                args = ["--replay", rows, given["commands"]]
            else:
                raise ValueError(f"No native example adapter for {name}")
            result = json.loads(subprocess.check_output([exe, *args], timeout=10))
            for field, expected in case["expect"].items():
                tests.assertIs(type(result[field]), type(expected))
                tests.assertEqual(result[field], expected, f"{name} {args} {field}")
            count += 1

    with TemporaryDirectory() as folder:
        path = Path(folder) / "relay.html"
        subprocess.check_output([exe, "--export", str(path)], timeout=30)
        data = path.read_text(encoding="utf-8").split("const rooms = ", 1)[1]
        levels, _ = json.JSONDecoder().raw_decode(data)

    check_graph = runpy.run_path(str(Path(__file__).with_name("relay.rules.py")))["check_graph"]
    tests.assertEqual([level["par"] for level in levels], [6, 7, 9, 8, 14, 17])
    total = 0
    for level in levels:
        room = SimpleNamespace(rows=level["rows"], name=level["name"])
        total += check_graph(tests, room, level)
    print(f"Passed {count} Relay examples, {total:,} states and {total * 4:,} transitions.")


if __name__ == "__main__":
    run(sys.argv[1], json.load(sys.stdin))
