"""Exercise the profile's dependency selection without compiling or changing accepted artifacts."""

import hashlib
import json
import shutil
import unittest

from test_portable import ROOT, TemporaryDriver


class MixedProfileTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        for name in ("src", "generated"):
            shutil.copytree(ROOT / name, self.project / name, ignore=shutil.ignore_patterns("tmp*", "__pycache__"))
        shutil.copy(ROOT / "promptc.toml", self.project)
        self.src = self.project / "src/similarity.prompt"
        self.gen = self.project / "generated"
        self.profile = ("--profile", "accelerated")

    def test_native_dependency_replaces_only_the_python_dependency(self):
        record = json.loads((self.gen / "accelerated/similarity.lock.json").read_bytes())
        expected = hashlib.sha256((self.gen / "cpp/vectors.lock.json").read_bytes()).hexdigest()
        self.assertEqual(record["dependency_locks_sha256"], {"vectors": expected})
        self.cli("verify", self.src, *self.profile)
        py = self.gen / "python/vectors.py"
        original = py.read_bytes()
        py.write_bytes(original + b"\n")
        self.cli("verify", self.src, *self.profile)
        self.assertIn("Stale snapshot for vectors", self.cli("verify", self.src, ok=False))
        py.write_bytes(original)
        header = self.gen / "cpp/vectors.hpp"
        header.write_bytes(header.read_bytes() + b"\n")
        self.assertIn("Stale snapshot for vectors", self.cli("verify", self.src, *self.profile, ok=False))
        self.cli("verify", self.src)

    def test_edited_adapter_is_detected(self):
        wrapper = self.gen / "accelerated/vectors.bind.cpp"
        wrapper.write_bytes(wrapper.read_bytes() + b"// extra export\n")
        self.assertIn("Stale binding", self.cli("verify", self.src, *self.profile, ok=False))
        self.cli("verify", self.src, "--target", "all")

    def test_profile_must_match_direct_uses(self):
        error = self.cli("verify", self.project / "src/jobs.prompt", *self.profile, ok=False)
        self.assertIn("missing from Uses", error)

    def test_unregistered_backend_produces_a_draft_only(self):
        fixture = self.project / "response.txt"
        fixture.write_text("pub const answer: i64 = 42;\n")
        result = self.cli("build", self.src, "--target", "zig", "--fixture", fixture)
        self.assertIn("Unverified", result)
        self.assertEqual((self.project / "build/drafts/zig/similarity.zig").read_bytes(), fixture.read_bytes())
        self.assertFalse((self.gen / "zig").exists())
        self.assertIn("Unregistered", self.cli("verify", self.src, "--target", "zig", ok=False))


if __name__ == "__main__":
    unittest.main()
