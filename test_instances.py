"""Verify project instances and binding snapshots without a model or native toolchain."""

import hashlib
import json
import shutil
import unittest

from promptc import split_response
from test_portable import ROOT, TemporaryDriver


class InstanceTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        self.gen = self.project / "generated/similarity"
        for name in ("src", "bindings", "generated/similarity", "specs"):
            shutil.copytree(ROOT / name, self.project / name, ignore=shutil.ignore_patterns("tmp*", "__pycache__"))
        shutil.copy(ROOT / "promptc.toml", self.project)
        self.src = self.project / "src/similarity.prompt"
        self.vectors = self.project / "src/vectors.prompt"
        self.binding = self.project / "bindings/vectors.prompt"
        self.mixed = self.gen / "accelerated"
        self.select = ("--instance", "accelerated")

    def test_cpp_response_always_contains_both_files(self):
        payload = {"hpp": "int value();", "cpp": "int value() { return 0; }"}
        self.assertEqual(split_response(json.dumps(payload)), (payload["cpp"].encode(), payload["hpp"].encode()))
        for bad in ({"hpp": "int value();"}, {"cpp": "..."}, dict(payload, hpp=""),
                    dict(payload, extra="..."), dict(payload, cpp=3)):
            with self.assertRaises(ValueError):
                split_response(json.dumps(bad))

    def test_instance_selection_and_aliases(self):
        self.cli("verify", self.src, "--instance", "all")
        self.cli("verify", self.src, "--profile", "accelerated")
        self.cli("verify", self.src, "--target", "C++")
        self.assertIn("Unknown instance", self.cli("verify", self.src, "--instance", "absent", ok=False))
        self.assertIn("Unknown instance", self.cli("verify", self.src, "--target", "zig", ok=False))
        self.assertIn("Unregistered", self.cli("verify", self.src, "--target", "unknownlang", ok=False))

        # Mixed instances are selected by name, even when their host is Python.
        wrapper = self.mixed / "vectors.bind.cpp"
        wrapper.write_bytes(wrapper.read_bytes() + b"// edited\n")
        self.assertIn("Stale binding", self.cli("verify", self.src, "--instance", "all", ok=False))
        self.cli("verify", self.src, "--target", "all")

    def test_check_validates_a_selected_binding_without_locks(self):
        for lock in self.mixed.glob("*.lock.json"):
            lock.unlink()
        self.cli("check", self.src, *self.select)
        self.cli("check", self.binding, *self.select)
        self.assertIn("does not select", self.cli("check", self.binding, "--instance", "python", ok=False))
        self.binding.write_text(self.binding.read_text().replace("    add\n", "    add\n    helper\n"))
        self.assertIn("vectors.helper", self.cli("check", self.src, *self.select, ok=False))
        self.cli("check", self.src, "--instance", "python")

    def test_named_instance_can_override_the_same_language(self):
        other = self.gen / "release"
        shutil.copytree(self.gen / "cpp", other)
        config = other / "instance.toml"
        config.write_text(config.read_text().replace("c++23", "c++20"))
        self.cli("snapshot", self.vectors, "--instance", "release")
        self.cli("snapshot", self.src, "--instance", "release")
        self.cli("verify", self.src, "--instance", "all")
        lock = json.loads((other / "similarity.lock.json").read_bytes())
        self.assertEqual(lock["instance"], "release")
        self.assertEqual(lock["target"], "C++")
        self.assertEqual(lock["settings"]["standard"], "c++20")
        self.assertEqual(lock["header"], "similarity.hpp")
        self.assertEqual(lock["output"], "similarity.cpp")

    def test_single_language_edits_leave_the_mixed_instance_intact(self):
        for name in ("python/vectors.py", "python/similarity.py", "cpp/vectors.hpp",
                     "cpp/vectors.cpp", "rust/instance.toml"):
            with self.subTest(file=name):
                path = self.gen / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                instance = path.parent.name
                error = self.cli("verify", self.src, "--instance", instance, ok=False)
                self.assertIn("Stale snapshot", error)
                self.cli("verify", self.src, *self.select)
                path.write_bytes(original)

    def test_mixed_instance_pins_both_cpp_files_the_host_and_settings(self):
        for name in ("vectors.hpp", "vectors.cpp", "similarity.py", "instance.toml"):
            with self.subTest(file=name):
                path = self.mixed / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertIn("Stale snapshot", self.cli("verify", self.src, *self.select, ok=False))
                self.cli("verify", self.src, "--target", "all")
                path.write_bytes(original)

    def test_snapshot_rebuilds_locks_and_wrapper_from_sources_alone(self):
        for lock in self.gen.glob("*/*.lock.json"):
            lock.unlink()
        wrapper = self.mixed / "vectors.bind.cpp"
        wrapper.unlink()
        self.cli("snapshot", self.vectors, "--instance", "all")
        self.cli("snapshot", self.src, "--instance", "all")
        self.cli("verify", self.src, "--instance", "all")
        self.assertTrue(wrapper.is_file())
        self.assertFalse((self.project / "build").exists())
        for name in ("python", "cpp", "rust", "accelerated"):
            with self.subTest(instance=name):
                folder = self.gen / name
                dependency = (folder / "vectors.lock.json").read_bytes()
                host = json.loads((folder / "similarity.lock.json").read_bytes())
                self.assertEqual(host["dependency_locks_sha256"], {"vectors": hashlib.sha256(dependency).hexdigest()})
                self.assertEqual(host["validation"], "source-only")
                self.assertEqual(json.loads(dependency)["validation"], "source-only")

    def test_binding_prompt_controls_the_wrapper(self):
        tree = json.loads(self.cli("ast", self.binding))
        self.assertEqual(tree["binding"], "vectors")
        self.assertEqual(tree["functions"], {"dot": "dot", "add": "add"})
        self.cli("check", self.binding)
        description = "Vector operations for Python."
        self.binding.write_text(self.binding.read_text().replace(tree["description"], description))
        self.assertIn("Stale binding", self.cli("verify", self.src, *self.select, ok=False))
        self.cli("verify", self.src)  # The default Python instance has no binding.
        self.cli("snapshot", self.src, *self.select)
        self.assertIn(description, (self.mixed / "vectors.bind.cpp").read_text())
        self.cli("verify", self.src, *self.select)

    def test_binding_aliases_change_the_api_visible_to_the_host(self):
        self.binding.write_text(self.binding.read_text().replace("    dot\n", "    dot as inner_product\n"))
        self.cli("check", self.binding)
        self.assertIn("vectors.dot", self.cli("snapshot", self.src, *self.select, ok=False))
        host = self.mixed / "similarity.py"
        host.write_text(host.read_text().replace("vectors.dot", "vectors.inner_product"))
        self.cli("snapshot", self.src, *self.select)
        self.cli("verify", self.src, *self.select)
        wrapper = (self.mixed / "vectors.bind.cpp").read_text()
        self.assertIn('m.def("inner_product"', wrapper)
        self.assertNotIn('m.def("dot"', wrapper)
        self.cli("verify", self.src, "--target", "all")

    def test_binding_cannot_publish_a_private_cpp_helper(self):
        self.binding.write_text(self.binding.read_text().replace("    add\n", "    add\n    check_size\n"))
        self.assertIn("vectors.check_size", self.cli("check", self.binding, ok=False))
        self.assertIn("vectors.check_size", self.cli("snapshot", self.src, *self.select, ok=False))


if __name__ == "__main__":
    unittest.main()
