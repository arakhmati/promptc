"""Language layers, package visibility and selective module imports."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import promptc
from promptc_language import strategy, surface
from test_portable import ROOT


class LanguageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lib = self.root / "events.prompt"
        self.lib.write_text("""Module: library
Package: forest.sim

Public Class Cell:
  Fields:
    heat: int32
Internal Constant LIMIT: integer = 9
Private Constant SEED: integer = 42
Private Constant _SEED: integer = 43
""")
        self.app = self.root / "game.prompt"

    def use(self, names, package="forest.sim", owner="forest.sim"):
        self.app.write_text(f"""Package: {package}
Uses:
  {owner}.events as engine: {names}

Public Function view:
  Inputs:
    cell: engine.Cell
  Returns: int32
  Behavior:
    Read the heat.
""")
        return promptc.load_module(self.app)

    def test_visibility_is_recorded_for_each_declaration(self):
        tree = promptc.parse("""Package: forest.sim
Public Class Cell:
Internal Constant LIMIT: integer = 9
Private Variable count: integer = 0
Internal Variant Weather:
  Calm: none
  Wind: integer
Private Pure Function first[T]:
  Inputs:
    items: List[T]
  Returns: T
  Behavior:
    Return the first item.
Public Function reset:
  Inputs:
  Returns: none
  Behavior:
    Reset the count.
""")
        self.assertEqual(tree["visibility"], {
            "Cell": "public", "LIMIT": "internal", "count": "private",
            "Weather": "internal", "first": "private", "reset": "public",
        })
        self.assertTrue(tree["functions"]["first"]["pure"])
        self.assertNotIn("pure", tree["functions"]["reset"])

    def test_missing_visibility_points_to_the_unmarked_declaration(self):
        function = "Function read:\n  Inputs:\n  Returns: integer\n  Behavior:\n    Return zero."
        for declaration in ("Class Cell:", "Variant Weather:\n  Calm: none", function,
                            "Pure " + function, "Constant SEED: integer = 42", "Variable count: integer = 0"):
            with self.subTest(declaration=declaration):
                with self.assertRaisesRegex(ValueError, "^Line 3:") as error:
                    promptc.parse("Public Constant LIMIT: integer = 9\n\n" + declaration)
                for modifier in ("Public", "Internal", "Private"):
                    self.assertIn(modifier, str(error.exception))

    def test_invalid_visibility(self):
        for declaration in ("Private Private Class Cell:", "Public Internal Class Cell:",
                            "Pure Public Function read:\n  Inputs:\n  Returns: integer\n  Behavior:\n    Return zero."):
            with self.subTest(declaration=declaration), self.assertRaisesRegex(ValueError, "^Line 2:"):
                promptc.parse("Package: forest.sim\n" + declaration)
        with self.assertRaisesRegex(ValueError, r"^Line 1:.*[Pp]ackage"):
            promptc.parse("Internal Class Cell:")

    def test_visibility(self):
        data = self.use("Cell, LIMIT")
        tree = data.deps["events"].api
        self.assertEqual(tree["visibility"]["_SEED"], "private")
        self.assertEqual(promptc.public_names(surface(tree)), {"Cell"})
        self.assertEqual(promptc.public_names(surface(tree, data.tree, "events")), {"Cell", "LIMIT"})
        self.use("Cell", package="forest.ui")
        for names, owner in [("Cell, SEED", "forest.sim"), ("Cell, _SEED", "forest.sim"),
                             ("Cell, LIMIT", "forest.ui"),
                             ("Cell, unknown", "forest.sim"), ("LIMIT", "forest.sim")]:
            with self.assertRaises(ValueError):
                self.use(names, package=owner)
        with self.assertRaisesRegex(ValueError, "does not belong"):
            self.use("Cell", owner="elsewhere")

    def test_re_exports_cannot_promote_an_internal_type(self):
        self.lib.write_text("Module: library\nPackage: forest.sim\nPublic Class Cell:\nInternal Class Event:\n")
        headers = "Module: library\nPackage: forest.sim\nUses: events\nExports: "
        self.app.write_text(headers + "Cell\n")
        self.assertEqual(promptc.public_names(surface(promptc.load_module(self.app).api)), {"Cell"})
        self.app.write_text(headers + "Event\n")
        with self.assertRaisesRegex(ValueError, "Event"):
            promptc.load_module(self.app)

    def test_target_layers_are_independent(self):
        src = self.root / "spread.prompt"
        tree = {"functions": {"advance": {}}}
        template = "Implementation: spread\nTarget: cuda\n{}Function advance:\n  Configuration:\n    unroll: {}\n"
        src.with_suffix(".cuda.prompt").write_text(template.format("", 2) + "    threads: 256\n")
        src.with_suffix(".cuda.sm_90.prompt").write_text(template.format("Architecture: sm_90\n", 4))
        self.assertEqual(strategy(src, tree, "rust", {}), ({}, {}))
        base, _ = strategy(src, tree, "cuda", {})
        effective, hashes = strategy(src, tree, "cuda", {"arch": "sm_90"})
        self.assertEqual(base["advance"]["configuration"]["unroll"], 2)
        self.assertEqual(effective["advance"]["configuration"], {"unroll": 4, "threads": 256})
        self.assertEqual(len(hashes), 2)
        self.assertEqual(tree, {"functions": {"advance": {}}})

    def test_generation_includes_exact_output_spec_and_guidance(self):
        mod = promptc.load_module(ROOT / "src/wildfire.prompt")
        project = mod.project.select_instance("python")
        with patch("promptc.generate", side_effect=RuntimeError("intercept")) as request:
            with self.assertRaisesRegex(RuntimeError, "intercept"):
                promptc.build(mod, "regenerate", "Python", {}, project, SimpleNamespace())
        context = request.call_args.args[-1]
        self.assertEqual(context["source_spec"]["source"], "generated/emberline/python/wildfire.py")
        self.assertEqual(context["implementation"]["forecast"]["configuration"]["_TILE_ROWS"], 32)
