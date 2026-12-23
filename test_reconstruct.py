"""Check reproducible builds, independent release pins and fail-closed restoration."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import promptc
from promptc_reconstruct import pack, rebuild, validate


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ReconstructionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root, self.work, self.archive = base / "source", base / "work", base / "app.zip"
        self.work.mkdir()
        (self.root / "specs").mkdir(parents=True)
        (self.root / "specs/build.py.prompt").write_text(
            "Script: build.py\n  Behavior:\n    Copy the last two bytes.\n  Examples:\n"
            '    Given:\n      text: "book"\n    Expect:\n      suffix: "ok"\n')
        (self.root / "data.bin").write_bytes(b"\x00\xff\xfe\r\nok")
        (self.root / "build.py").write_text(
            "from pathlib import Path\n"
            "Path('dist').mkdir()\n"
            "Path('dist/app').write_bytes(Path('data.bin').read_bytes()[-2:])\n")
        self.recipe = {"files": ["specs/build.py.prompt", "build.py", "data.bin"],
                       "command": ["{python}", "-B", "build.py"],
                       "outputs": {"dist/app": sha(b"ok")}}

    def test_portable_and_deterministic(self):
        pin = pack(self.root, self.recipe, self.archive)
        original = self.archive.read_bytes()
        self.assertEqual(pin, sha(original))
        os.utime(self.root / "data.bin", (1, 1))
        self.recipe["files"].reverse()
        self.assertEqual(pack(self.root, self.recipe, self.archive), pin)
        self.assertEqual(self.archive.read_bytes(), original)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(archive.namelist(), sorted(archive.namelist()))
            self.assertEqual([promptc.parse(archive.read(n).decode())["source"]
                              for n in archive.namelist()], ["build.py", "data.bin", "build.py"])
        self.root.rename(self.root.with_name("unavailable"))
        report = rebuild(self.root, self.recipe, self.work, self.archive, pin)
        self.assertEqual(report, {"files": 3, "sha256": pin, "outputs": self.recipe["outputs"]})
        self.assertEqual((self.work / "data.bin").read_bytes(), b"\x00\xff\xfe\r\nok")
        self.assertEqual((self.work / "dist/app").read_bytes(), b"ok")
        self.assertFalse(self.root.exists())

    def test_workspace_and_release_pin(self):
        pin = pack(self.root, self.recipe, self.archive)
        report = rebuild(self.root, self.recipe, self.work)
        self.assertEqual(report["sha256"], pin)
        self.assertFalse((self.root / "dist").exists())
        with self.assertRaisesRegex(ValueError, "empty"):
            rebuild(self.root, self.recipe, self.work)
        (self.root / "data.bin").write_bytes(b"no")
        for verify in (True, False):
            with tempfile.TemporaryDirectory() as temp:
                if verify:
                    with self.assertRaisesRegex(ValueError, "dist/app.*" + sha(b"ok") + ".*" + sha(b"no")):
                        rebuild(self.root, self.recipe, Path(temp))
                else:
                    result = rebuild(self.root, self.recipe, Path(temp), verify=False)
                    self.assertEqual(result["outputs"], {"dist/app": sha(b"no")})

    def test_bad_recipes(self):
        validate(self.root, self.recipe)
        for invalid in ({"command": "sh build.py"}, {"command": []}, {"command": [1]},
                        {"files": "build.py"}, {"files": ["build.py"]},
                        {"other": 1}, {"outputs": {}}, {"outputs": {"app": "x"}},
                        {"outputs": {"../external": sha(b"")}},
                        {"outputs": {"data.bin": sha(b"")}}):
            with self.subTest(invalid), self.assertRaises(ValueError):
                validate(self.root, {**self.recipe, **invalid})
        for path in ("/etc/passwd", r"C:\bad", "a/../b", "a/./b", "a//b", "a/", "..", "x*",
                     "references/a", "COM1.bin", "data.bin", "DATA.bin", "specs",
                     "specs/build.py.prompt/sub", "SPECS/another.prompt", None):
            with self.subTest(path), self.assertRaises(ValueError):
                validate(self.root, {**self.recipe, "files": self.recipe["files"] + [path]})

    def reject(self, digest):
        with patch("promptc_reconstruct.subprocess.run") as run:
            with self.assertRaises(ValueError):
                rebuild(self.root, self.recipe, self.work, self.archive, digest)
            run.assert_not_called()
        self.assertEqual(list(self.work.iterdir()), [])

    def test_untrusted_archive(self):
        pack(self.root, self.recipe, self.archive)
        self.reject(None)
        self.reject("0" * 64)
        self.archive.write_bytes(b"broken")
        self.reject(sha(self.archive.read_bytes()))

    def test_verified_pin_still_requires_intact_safe_members(self):
        pack(self.root, self.recipe, self.archive)
        with zipfile.ZipFile(self.archive) as archive:
            rows = [(entry, archive.read(entry)) for entry in archive.infolist()]
        info, reference = rows[0]
        link = zipfile.ZipInfo(info.filename)
        link.external_attr = 0o120777 << 16
        for attack, changes in {
                "missing": rows[1:],
                "duplicate": rows + rows[:1],
                "symlink": [(link, reference)] + rows[1:],
                "traversal": rows + [("../unexpected", b"bad")],
                "damaged": [(info, reference.replace(b"sha256", b"broken"))] + rows[1:],
                "swapped": [(info, rows[1][1])] + rows[1:],
        }.items():
            with self.subTest(attack), warnings.catch_warnings():
                warnings.filterwarnings("ignore", "Duplicate name", UserWarning)
                with zipfile.ZipFile(self.archive, "w") as archive:
                    for entry, data in changes:
                        archive.writestr(entry, data)
                self.reject(sha(self.archive.read_bytes()))
        self.assertFalse((self.work.parent / "unexpected").exists())

    def test_input_aliases(self):
        script = self.root / "build.py"
        with self.assertRaises(ValueError):
            pack(self.root, self.recipe, script)
        link = self.root.with_name("link")
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            pack(link, self.recipe, self.archive)
        source = self.root / "data.bin"
        source.rename(self.root / "original")
        source.symlink_to("original")
        with self.assertRaisesRegex(ValueError, "Symlink"):
            pack(self.root, self.recipe, self.archive)
        self.assertFalse(self.archive.exists())

    def test_build_failure_missing_or_linked_outputs(self):
        for script, error in [
            ("raise SystemExit(7)", "exited 7"),
            ("pass", "Missing.*dist/app"),
            ("from pathlib import Path\nPath('dist').symlink_to('.')", "Symlink"),
        ]:
            with self.subTest(script), tempfile.TemporaryDirectory() as temp:
                (self.root / "build.py").write_text(script)
                with self.assertRaisesRegex(ValueError, error):
                    rebuild(self.root, self.recipe, Path(temp), verify=False)


if __name__ == "__main__":
    unittest.main()
