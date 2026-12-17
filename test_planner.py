"""Plan the real Emberline dependency graph and repair Python candidates offline."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO
import json
import os
import runpy
import shutil
import sys
import unittest
from unittest.mock import patch

from test_portable import ROOT, TemporaryDriver


EXTRA_CASE = """
    Given:
      heat: [[3]]
      wind: 0
    Expect:
      result: [[2]]
"""


class PlannerTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, PATH="/nonexistent"))
        for name in ("src", "bindings", "specs", "generated/emberline"):
            shutil.copytree(ROOT / name, self.project / name,
                            ignore=shutil.ignore_patterns("__pycache__", "tmp-promptc-*"))
        shutil.copyfile(ROOT / "promptc.toml", self.project / "promptc.toml")
        self.src = self.project / "src/emberline.prompt"
        self.leaf = self.src.with_name("wildfire.prompt")
        self.generated = self.project / "generated/emberline"
        self.python = self.generated / "python"

    def plan(self, instance="python"):
        return json.loads(self.cli("plan", self.src, "--instance", instance, "--json"))

    def actions(self, instance="python"):
        return [(row["module"], row["action"]) for row in self.plan(instance)]

    def files(self):
        return {path.relative_to(self.generated): path.read_bytes()
                for path in self.generated.rglob("*") if path.is_file()}

    def edit(self, path, before, after):
        original = path.read_text(encoding="utf-8")
        self.assertIn(before, original)
        path.write_text(original.replace(before, after, 1), encoding="utf-8")

    def test_clean_plan_is_read_only_and_dependencies_precede_callers(self):
        before = self.files()
        rows = self.plan("all")
        self.assertEqual(len(rows), 9)
        self.assertEqual({row["action"] for row in rows}, {"reuse"})
        self.assertEqual([(row["module"], row["target"]) for row in rows if row["instance"] == "hybrid"],
                         [("fire_grid", "CUDA"), ("wildfire", "C++"), ("emberline", "Python")])
        self.assertEqual(self.files(), before)
        self.assertFalse((self.project / "build").exists())

    def test_public_api_change_regenerates_the_caller(self):
        self.edit(self.leaf, "wind: integer", "wind: int32")
        dependency, host = self.plan()
        self.assertEqual(dependency["action"], "regenerate")
        self.assertIn("api", dependency["reason"])
        self.assertEqual(host["action"], "regenerate")
        self.assertIn("wildfire API", host["reason"])
        before = self.files()
        failure = self.cli("sync", self.src, "--instance", "python", ok=False)
        self.assertIn("--model", failure)
        self.assertEqual(self.files(), before)

    def test_behavior_change_retests_python_and_relinks_native_callers(self):
        self.edit(self.leaf, "gains one heat", "gains two heat")
        dependency, host = self.plan()
        self.assertEqual((dependency["action"], dependency["reason"]), ("regenerate", "behavior"))
        self.assertEqual(host["action"], "retest")
        self.assertEqual(self.actions("cpp"), [("wildfire", "regenerate"), ("emberline", "relink")])
        self.assertEqual(self.actions("hybrid"), [
            ("fire_grid", "reuse"), ("wildfire", "regenerate"), ("emberline", "relink"),
        ])

    def test_change_to_one_import_preserves_a_clean_sibling(self):
        # Give the game a second direct dependency so this exercises a branch.
        self.edit(self.project / "promptc.toml", '["emberline", "wildfire"]',
                  '["emberline", "wildfire", "scoring"]')
        self.edit(self.src, "  emberline.wildfire: forecast",
                  "  emberline.wildfire: forecast\n  emberline.scoring: double")
        scoring = self.src.with_name("scoring.prompt")
        scoring.write_text("Module: library\nPackage: emberline\n" + DOUBLE)
        (self.python / "scoring.py").write_text(GOOD)
        for source in (scoring, self.src):
            self.cli("snapshot", source, "--instance", "python")
        self.edit(self.leaf, "gains one heat", "gains two heat")
        self.assertEqual(self.actions(), [
            ("wildfire", "regenerate"), ("scoring", "reuse"), ("emberline", "retest"),
        ])

    def test_strategy_and_source_prompts_affect_only_the_selected_instance(self):
        for relative, old, new, reason in (
            ("src/wildfire.python.prompt", "_TILE_ROWS: 32", "_TILE_ROWS: 16", "strategy"),
            ("specs/generated/emberline/python/wildfire.py.prompt", "scalar stencil", "scalar loop", "file_prompts"),
        ):
            path = self.project / relative
            original = path.read_bytes()
            with self.subTest(path=relative):
                self.edit(path, old, new)
                changed = [(r["instance"], r["module"], r["action"], r["reason"])
                           for r in self.plan("all") if r["action"] != "reuse"]
                self.assertEqual(changed, [
                    ("python", "wildfire", "regenerate", reason),
                    ("python", "emberline", "retest", "changed dependency wildfire"),
                ])
            path.write_bytes(original)

    def test_tests_and_assets_retest_only_their_owner(self):
        for relative, reason in (
            ("src/emberline.rules.py", "test or asset changed"),
            ("src/emberline.js", "test or asset changed"),
            ("specs/src/emberline.js.prompt", "examples or checks changed"),
        ):
            path = self.project / relative
            original = path.read_bytes()
            with self.subTest(path=relative):
                path.write_bytes(original + b"\n")
                dependency, host = self.plan()
                self.assertEqual(dependency["action"], "reuse")
                self.assertEqual((host["action"], host["reason"]), ("retest", reason))
            path.write_bytes(original)
        self.edit(self.leaf.with_suffix(".test.prompt"), "Trials: 24", "Trials: 25")
        dependency, host = self.plan()
        self.assertEqual((dependency["action"], dependency["reason"]), ("retest", "examples or checks changed"))
        self.assertEqual(host["action"], "retest")

    def test_changed_wrapper_and_binding_prompt_have_distinct_actions(self):
        wrapper = self.generated / "hybrid/wildfire.bind.cpp"
        wrapper.write_bytes(wrapper.read_bytes() + b"\n")
        self.assertEqual(self.actions("hybrid"), [
            ("fire_grid", "reuse"), ("wildfire", "reuse"), ("emberline", "relink"),
        ])
        self.edit(self.project / "bindings/wildfire.prompt", "Forecast one turn", "Advance one turn")
        self.assertEqual(self.actions("hybrid"), [
            ("fire_grid", "reuse"), ("wildfire", "reuse"), ("emberline", "regenerate"),
        ])
        self.assertEqual(self.actions(), [("wildfire", "reuse"), ("emberline", "reuse")])

    def test_metadata_and_authored_edits_do_not_request_a_model(self):
        self.edit(self.src, "Linear work and space", "Linear time and space")
        self.assertEqual(self.actions(), [("wildfire", "reuse"), ("emberline", "relock")])
        code = self.python / "emberline.py"
        code.write_bytes(code.read_bytes() + b"\n")
        self.assertEqual(self.actions(), [("wildfire", "reuse"), ("emberline", "retest")])

    def prepare_sync(self):
        # The Python-only fixture uses no features newer than the driver's 3.11 minimum.
        if sys.version_info < (3, 12):
            self.edit(self.python / "instance.toml", 'version = "3.12"', 'version = "3.11"')
            for source in (self.leaf, self.src):
                self.cli("snapshot", source, "--instance", "python")
        self.leaf.write_bytes(self.leaf.read_bytes() + EXTRA_CASE.encode())

    def test_example_only_sync_retests_and_verifies_without_a_model(self):
        before = self.files()
        self.prepare_sync()
        self.assertEqual(self.actions(), [("wildfire", "retest"), ("emberline", "retest")])
        self.cli("sync", self.src, "--instance", "python")
        self.cli("verify", self.src, "--instance", "python")
        self.assertEqual(self.actions(), [("wildfire", "reuse"), ("emberline", "reuse")])
        changed = {p.as_posix() for p, data in self.files().items() if before.get(p) != data}
        self.assertEqual(changed - {"python/instance.toml"}, {"python/wildfire.lock.json", "python/emberline.lock.json"})
        leaf = self.python / "wildfire.lock.json"
        host = json.loads((self.python / "emberline.lock.json").read_bytes())
        self.assertEqual(host["dependency_locks_sha256"]["wildfire"], hashlib.sha256(leaf.read_bytes()).hexdigest())
        self.assertEqual(host["validation"], "tested")

    def test_failure_after_dependency_acceptance_rolls_back_the_whole_sync(self):
        self.prepare_sync()
        self.edit(self.src, "result: [[2]]", "result: [[8]]")
        before = self.files()
        failure = self.cli("sync", self.src, "--instance", "python", ok=False)
        self.assertIn("expected [[8]], got [[2]]", failure)
        self.assertEqual(self.files(), before)
        self.assertFalse(list(self.generated.rglob("tmp-promptc-*")))
        self.assertEqual(self.actions(), [("wildfire", "retest"), ("emberline", "retest")])


DOUBLE = """Public Pure Function double:
  Inputs:
    value: integer
  Returns: integer
  Behavior:
    Return twice the value.
  Examples:
    Given:
      value: 3
    Expect:
      result: 6
"""
GOOD = "def double(value):\n    return 2 * value\n"
WRONG = "def double(value):\n    return value + 1\n"
BROKEN = "def double(value)\n    return 2 * value\n"


class RepairTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, PATH="/nonexistent"))
        self.src.write_text(DOUBLE)
        self.output = self.src.with_suffix(".py")
        self.lock = self.src.with_suffix(".lock.json")
        for name, code in (("good", GOOD), ("wrong", WRONG), ("broken", BROKEN)):
            (self.project / name).write_text(code)

    def test_retry_fixture_publishes_only_the_verified_replacement(self):
        self.cli("regenerate", self.src, "--fixture", "broken", "--retry-fixture", "wrong",
                 "--retry-fixture", "good")
        self.assertEqual(self.output.read_text(), GOOD)
        record = json.loads(self.lock.read_bytes())
        self.assertEqual(record["generation"]["attempts"], 3)
        self.assertEqual(record["generation"]["sha256"], hashlib.sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(self.src.read_text(), DOUBLE)
        self.cli("verify", self.src)

    def test_exhaustion_preserves_an_existing_snapshot_and_leaves_no_new_one(self):
        failure = self.cli("regenerate", self.src, "--fixture", "broken", "--retry-fixture", "wrong", ok=False)
        self.assertIn("expected 6, got 4", failure)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.lock.exists())
        self.cli("regenerate", self.src, "--fixture", "good")
        original = self.output.read_bytes(), self.lock.read_bytes()
        failure = self.cli("regenerate", self.src, "--fixture", "wrong", "--retry-fixture", "good",
                           "--attempts", "1", ok=False)
        self.assertIn("expected 6, got 4", failure)
        self.assertEqual((self.output.read_bytes(), self.lock.read_bytes()), original)
        self.assertFalse(list(self.project.glob("tmp-promptc-*")))
        self.cli("verify", self.src)

    def test_local_model_repair_replays_the_previous_candidate_and_test_diagnostic(self):
        def reply(text):
            return BytesIO(json.dumps({"response": text, "model": "local-test"}).encode())

        argv = [str(self.driver), "regenerate", str(self.src), "--model", "local-test"]
        with (patch("urllib.request.urlopen", side_effect=[reply(BROKEN), reply(WRONG), reply(GOOD)]) as send,
              patch.object(sys, "argv", argv), patch.object(sys, "path", sys.path.copy()),
              redirect_stdout(StringIO()), redirect_stderr(StringIO())):
            runpy.run_path(str(self.driver), run_name="__main__")
        prompts = [json.loads(request.args[0].data)["prompt"] for request in send.call_args_list]
        self.assertEqual(len(prompts), 3)
        contracts = [json.loads(prompt.rsplit("\n", 1)[1]) for prompt in prompts]
        self.assertEqual(contracts, [json.loads(self.cli("ast", self.src))] * 3)
        syntax, example = [json.loads(prompt.splitlines()[-3]) for prompt in prompts[1:]]
        self.assertEqual(syntax["previous"], BROKEN)
        self.assertIn("expected", syntax["diagnostic"])
        self.assertEqual(example["previous"], WRONG)
        self.assertIn("expected 6, got 4", example["diagnostic"])
        self.assertEqual(self.output.read_text(), GOOD)
        self.assertEqual(json.loads(self.lock.read_bytes())["generation"]["attempts"], 3)
        self.cli("verify", self.src)


if __name__ == "__main__":
    unittest.main()
