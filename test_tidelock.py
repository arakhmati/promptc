"""Exercise the actual loopback service and inspect the mixed CPU plan."""
import json
from pathlib import Path
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch

import play_tidelock as game
import promptc
from promptc_native_sources import build_commands


class TidelockTests(unittest.TestCase):
    def test_loopback_match(self):
        with game.serve(0, "python") as server:
            root = f"http://127.0.0.1:{server.server_port}/"
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            def invoke(state, orders, steps):
                req = Request(root+"step", json.dumps(dict(state=state, orders=orders, steps=steps)).encode())
                with urlopen(req, timeout=10) as res:
                    return json.load(res)
            try:
                with urlopen(root, timeout=10) as res:
                    html = res.read()
                self.assertEqual(html, game.page())
                self.assertNotIn(b'/*TIDELOCK_SHADER*/', html)
                self.assertNotIn(b'<script src=', html)
                first = invoke(None, [], 0)
                self.assertEqual(first, game.expand(game.pack(first)))
                next_state = invoke(first, [[3,24,16]], 2)
                self.assertEqual(next_state["tick"], 2)
                self.assertEqual(next_state["rally"][:3], [[24,16]]*3)
                self.assertEqual(len(next_state["units"]), 300)
                first["units"][1][3] = -1
                with self.assertRaises(HTTPError) as error:
                    invoke(first, [], 1)
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown()
                worker.join()

    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_cpu_hybrid(self, _platform):
        module = promptc.load_module(game.ROOT / "src/tidelock.prompt")
        project = module.project.select_instance("hybrid")
        links = promptc.binding_lines(module, project, "Python")
        self.assertEqual(len(links), 4)
        self.assertIn("pybind11 [advance]", links[0])
        settings = project.native_targets("battle")
        self.assertEqual({s["language"] for s in settings.values()}, {"rust","c","assembly"})
        commands = build_commands(settings, Path("stage"), [Path("battle.cpp")],
                                  Path("example.so"), shared=True, standard="c++20")
        self.assertIn("--emit=obj", commands[1])
        self.assertIn("stage/damage.o", commands[-1])
        self.assertNotIn("nvcc", str(commands))
