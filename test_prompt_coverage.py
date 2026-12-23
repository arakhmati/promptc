"""Exercise the repository coverage check without executing candidate code."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from check_all import ROOT, check_files


SPEC = """Test: {source}
  Behavior:
    Check that a fresh queue is empty.
  Examples:
    Given:
      items: []
    Expect:
      size: 0
"""


class PromptCoverageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_coverage_command(self):
        def run(*args):
            return subprocess.run([sys.executable, "-B", ROOT / "promptc.py", "coverage", *args],
                                  cwd=self.root, capture_output=True, text=True, timeout=30)

        self.write("vendor/immer/map.hpp", "")
        self.write("src/immer/sum.py", "raise AssertionError('never execute')")
        self.write("src/demo/template.jinja.cpp", "")
        self.write("promptc.toml", '[workspace]\nexclude_directories = ["vendor/immer", "vendor/optional"]')
        failure = run()
        self.assertEqual(failure.returncode, 1)
        self.assertNotIn("map.hpp", failure.stderr)
        paths = ["src/immer/sum.py", "src/demo/template.jinja.cpp"]
        for path in paths:
            self.assertIn(str(Path(path)), failure.stderr)
            self.write(f"specs/{path}.prompt", SPEC.format(source=path))
        result = run(self.root, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {p: f"specs/{p}.prompt" for p in paths})
        self.assertIn("Matched 2 source files", run().stdout)
        self.assertNotEqual(run("nonexistent").returncode, 0)

    def test_directory_exclusions_are_exact(self):
        self.write("src/api.py", "")
        for invalid in ("", ".", "/tmp", "../outside", "src/*", "src/api.py", "src//nested"):
            self.write("promptc.toml", "[workspace]\nexclude_directories = " + json.dumps([invalid]))
            with self.subTest(path=invalid), self.assertRaisesRegex(ValueError, "exclude_directories"):
                check_files(self.root)

    def test_repository_sources_have_prompts(self):
        coverage = check_files(ROOT)
        # The suite itself and the script that enforces coverage follow the rule.
        for name in ("test_prompt_coverage.py", "check_all.py"):
            self.assertEqual(coverage[Path(name)], Path("specs") / (name + ".prompt"))

    def test_new_tests_scripts_and_headers_need_their_own_prompts(self):
        paths = ["test_added.py", "tools/sample.sh", "src/helper_test.rs", "tools/run", "tools/replay.custom", "src/abi.h"]
        for name in paths:
            self.write(name, "#!/bin/sh\n" if name in ("tools/run", "tools/replay.custom") else "")
        with self.assertRaises(ValueError) as error:
            check_files(self.root)
        for name in paths:
            self.assertIn(name, str(error.exception))
            self.write(f"specs/{name}.prompt", SPEC.format(source=name))
        self.assertEqual(check_files(self.root), {
            Path(name): Path(f"specs/{name}.prompt") for name in paths
        })

    def test_configuration_is_data_even_if_a_tool_uses_a_script_extension(self):
        for name in ("game.json", "tools/controls.yaml", "game.cfg", "music.ini", "settings.custom"):
            self.write(name, "preset")
        self.write("tools/vite.config.js", "export default {}")
        self.write("tools/settings.py", "raise AssertionError('must not be executed')")
        manifest = self.write("promptc.toml", '[workspace]\nconfiguration_files = ["tools/vite.config.js", "tools/settings.py"]\n')
        self.assertEqual(check_files(self.root), {})
        self.write("tools/play.js", "")
        with self.assertRaisesRegex(ValueError, "Missing prompt for tools/play.js"):
            check_files(self.root)
        manifest.write_text('[workspace]\nconfiguration_files = ["tools/*.js"]\n')
        with self.assertRaisesRegex(ValueError, "exact relative file paths"):
            check_files(self.root)

    def test_builds_caches_and_exports_are_ignored(self):
        for path in ("build/old.py", "stl/build/queue.cpp", ".git/hooks/job.sh", "relay.html",
                     ".venv/tool.py", "__pycache__/old.py", "tools/node_modules/index.js"):
            self.write(path, "")
        self.assertEqual(check_files(self.root), {})

    def test_staging_an_example_does_not_hide_unrelated_sources(self):
        self.write("generated/signal_report/python/tmp-promptc-abcd/signal_ops.py", "")
        self.assertEqual(check_files(self.root), {})
        self.write("generated/signal_report/python/tmp_debug.py", "")
        with self.assertRaisesRegex(ValueError, "Missing prompt for .*tmp_debug.py"):
            check_files(self.root)

    def test_orphan_misnamed_and_malformed_file_specs_fail(self):
        source = "test_queue.py"
        spec = SPEC.format(source=source)
        self.write(f"specs/{source}.prompt", spec)
        with self.assertRaisesRegex(ValueError, "Missing source"):
            check_files(self.root)
        self.write(source, "")
        extra = self.write("specs/duplicate.py.prompt", spec)
        with self.assertRaisesRegex(ValueError, "mirror"):
            check_files(self.root)
        extra.unlink()
        self.write(f"specs/{source}.prompt", spec.replace("size: 0", "size: invalid"))
        with self.assertRaisesRegex(ValueError, "JSON"):
            check_files(self.root)

    def test_generated_source_needs_a_matching_lock_and_unique_spec(self):
        spec = self.write("src/values.prompt", "Public Constant LIMIT: integer = 1\n")
        output = self.write("generated/sample/python/values.py", "LIMIT = 1\n")
        source = output.relative_to(self.root)
        with self.assertRaisesRegex(ValueError, "Missing prompt"):
            check_files(self.root)
        record = {
            "source": spec.name,
            "output": output.name,
            "source_sha256": hashlib.sha256(spec.read_bytes()).hexdigest(),
            "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        }
        lock = self.write(source.with_suffix(".lock.json"), json.dumps(record))
        with self.assertRaisesRegex(ValueError, "Missing dedicated Source"):
            check_files(self.root)
        dedicated = Path(f"specs/{source.as_posix()}.prompt")
        self.write(dedicated, SPEC.replace("Test:", "Source:").format(source=source.as_posix()))
        self.assertEqual(check_files(self.root), {source: dedicated})
        pins = {source.as_posix(): hashlib.sha256((self.root / dedicated).read_bytes()).hexdigest()}
        lock.write_text(json.dumps({**record, "inputs": {"file_prompts": pins}}))
        self.assertEqual(check_files(self.root), {source: dedicated})
        spec_file = self.root / dedicated
        original = spec_file.read_text()
        spec_file.write_text(original.replace("queue", "list"))
        with self.assertRaisesRegex(ValueError, "Stale file prompt"):
            check_files(self.root)
        spec_file.write_text(original)
        for field in ("source", "output", "source_sha256", "output_sha256"):
            with self.subTest(field=field):
                lock.write_text(json.dumps({**record, field: "wrong"}))
                with self.assertRaises(ValueError):
                    check_files(self.root)
        lock.write_text(json.dumps(record))
        self.write(f"specs/{source.as_posix()}.prompt", SPEC.format(source=source.as_posix()))
        with self.assertRaisesRegex(ValueError, "Missing dedicated Source"):
            check_files(self.root)

    def test_binding_wrapper_must_match_the_configured_library(self):
        folder = Path("generated/geometry/mixed")
        wrapper = folder / "points.bind.cpp"
        self.write(wrapper, "")
        self.write(folder / "instance.toml",
                   '[bindings.app]\npoints = { via = "pybind11", prompt = "bindings/points.prompt" }\n')
        spec = Path("bindings/points.prompt")
        self.write(spec, "Binding points:\n  Functions:\n    distance\n")
        self.assertEqual(check_files(self.root), {wrapper: spec})
        self.write(spec, "Binding unrelated:\n  Functions:\n    distance\n")
        with self.assertRaisesRegex(ValueError, "Expected Binding points"):
            check_files(self.root)


if __name__ == "__main__":
    unittest.main()
