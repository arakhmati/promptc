"""Exercise the loopback launcher and backend selection without a native build."""

from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import play_emberline as game


MOVE = dict(heat=[[9]], wind=0, row=0, column=0)


class BrowserProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A checkout may already have optional builds. Keep these tests
        # independent of compiler availability and installed GPU drivers.
        cls.enterClassContext(patch.object(game.Handler, "log_message"))
        command = game.command

        def only_python(name):
            if name != "python":
                raise RuntimeError("Not installed")
            return command(name)

        with patch.object(game, "command", only_python):
            cls.server = game.GameServer(0, "python")
        thread = Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, path, move=None, headers=None):
        conn = HTTPConnection(*self.server.server_address, timeout=12)
        try:
            if move is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(move), headers or {})
            response = conn.getresponse()
            if response.getheader("Content-Type") == "application/json":
                return response.status, json.load(response)
            return response.status, response.read()
        finally:
            conn.close()

    def test_page_and_backends(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        status, page = self.request("/?live=1")
        self.assertEqual(status, 200)
        self.assertIn((game.ROOT / "src/emberline.js").read_bytes(), page)
        self.assertNotIn(b'<script src="emberline.js">', page)
        status, data = self.request("/backends")
        self.assertEqual(status, 200)
        self.assertEqual(data["selected"], "python")
        self.assertEqual([b["id"] for b in data["backends"]], ["python", "rust", "cpp", "hybrid"])
        for item in data["backends"]:
            self.assertEqual(item["available"], item["id"] == "python")
            self.assertEqual(bool(item["reason"]), not item["available"])
        self.assertEqual(self.request("/other")[0], 404)
        self.assertEqual(self.request("/backends", MOVE)[0], 404)

    def test_invalid_turns_do_not_launch_an_engine(self):
        with patch.object(game, "run") as runner:
            for query in ["?backend=../../python", "?backend=", "?backend=rust&backend=cpp", "?shell=x"]:
                self.assertEqual(self.request("/step" + query, MOVE)[0], 400)
            for move in [{}, {**MOVE, "extra": True}, {**MOVE, "row": False},
                         {**MOVE, "wind": 5}, {**MOVE, "column": -1}]:
                self.assertEqual(self.request("/step", move)[0], 400, move)
            for heat in ([], [[]], [[1], [1, 2]], [[True]], [[-1]], [[10]], [[1.0]]):
                self.assertEqual(self.request("/step", {**MOVE, "heat": heat})[0], 400)
            headers = {"Content-Length": str(game.MAX_BODY + 1)}
            self.assertEqual(self.request("/step", MOVE, headers)[0], 400)
            self.assertEqual(self.request("/step?backend=rust", MOVE)[0], 503)
            runner.assert_not_called()
        self.assertEqual(self.request("/step", MOVE), (200, {"heat": [[2]]}))

    def test_engine_selection_is_per_turn(self):
        with patch.dict(self.server.commands, {"cpp": ["cpp-player"]}), patch.object(game, "run") as run:
            run.return_value = "[[2]]"
            self.assertEqual(self.request("/step?backend=cpp", MOVE), (200, {"heat": [[2]]}))
            run.assert_called_once_with(["cpp-player", "--step", "0", "0", "0"], "9\n")
            run.reset_mock()
            run.side_effect = RuntimeError("GPU offline")
            self.assertEqual(self.request("/step?backend=cpp", MOVE)[0], 503)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(self.request("/step?backend=python", MOVE), (200, {"heat": [[2]]}))


class Engines(unittest.TestCase):
    def test_probe_and_result_validation(self):
        with patch.object(game, "command", return_value=["unbuilt"]), patch.object(game, "run") as run:
            run.return_value = "[[0, 0, -1, 0]]"
            commands, status = game.discover()
            self.assertFalse(commands)
            self.assertTrue(all("Incorrect" in item["reason"] for item in status))
            with self.assertRaisesRegex(RuntimeError, "Rust unavailable"):
                game.GameServer(0, "rust")
            for raw in ("error", "[[true]]", "[[1, 2]]", "[[-1]]", "[[12]]"):
                run.return_value = raw
                with self.assertRaises(RuntimeError):
                    game.step(["unbuilt"], **MOVE)
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("probe", 10)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                game.run(["unbuilt"])

    def test_hybrid_never_loads_a_python_reference(self):
        with TemporaryDirectory() as tmp, patch.object(game, "ROOT", Path(tmp)):
            folder = Path(tmp) / "build/emberline/hybrid"
            folder.mkdir(parents=True)
            (folder / "emberline.py").write_text("import wildfire")
            (folder / "wildfire.py").write_text("from pathlib import Path\nPath('loaded').touch()")
            with self.assertRaisesRegex(RuntimeError, "Missing build"):
                game.command("hybrid")
            (folder / ("wildfire" + game.EXTENSION_SUFFIXES[0])).write_bytes(b"not an extension")
            with self.assertRaises(RuntimeError):
                game.step(game.command("hybrid"), **MOVE)
            self.assertFalse((Path(tmp) / "loaded").exists())

    def test_only_explicit_builds(self):
        with (patch.object(game, "GameServer") as server, patch.object(subprocess, "run") as run,
              patch.object(game.webbrowser, "open") as browser, patch("builtins.print")):
            with patch.object(sys, "argv", ["play_emberline.py", "--no-browser"]):
                game.main()
            server.assert_called_once_with(0, "python")
            browser.assert_not_called()
            run.assert_not_called()
            with patch.object(sys, "argv", ["play_emberline.py", "--backend", "cpp", "--build", "cpp"]):
                game.main()
            run.assert_called_once_with([*game.PYTHON, "promptc.py", "build", "src/emberline.prompt",
                                         "--instance", "cpp"], cwd=game.ROOT, check=True)
            server.assert_called_with(0, "cpp")
            browser.assert_called_once()
            run.reset_mock()
            with patch.object(sys, "argv", ["play_emberline.py", "--build"]):
                game.main()
            self.assertEqual([call.args[0][-1] for call in run.call_args_list], list(game.OPTIONAL))


if __name__ == "__main__":
    unittest.main()
