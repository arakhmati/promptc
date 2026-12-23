"""Registry and runner integration tests with isolated staging directories."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from promptc import parse_type
import promptc_targets as targets


def sample(value=5):
    return {"functions": {"sum": {"inputs": {"a": "integer", "b": "integer"},
                                   "examples": [{"given": {"a": 2, "b": 3}, "expect": {"result": value}}]}}}


class RegistryTests(unittest.TestCase):
    def test_profiles(self):
        for slug, suffix in {"py": ".py", "C++": ".cpp", "rust": ".rs", "c": ".c", "js": ".js", "ts": ".ts",
                             "go": ".go", "C#": ".cs", "golang": ".go", "java": ".java", "kotlin": ".kt",
                             "swift": ".swift", "dart": ".dart", "ruby": ".rb", "php": ".php", "lua": ".lua",
                             "scala": ".scala", "R": ".R", "julia": ".jl", "zig": ".zig", "bash": ".sh",
                             "sql": ".sql", "HTML": ".html", "css": ".css", "WGSL": ".wgsl", "wasm": ".wat",
                             "perl": ".pl", "cuda": ".cu", "asm": ".S"}.items():
            profile = targets.profile(slug)
            self.assertEqual(profile["extension"], suffix)
            self.assertIn(suffix.lower(), targets.SOURCE_SUFFIXES)
            self.assertEqual(targets.SLUG[profile["name"]], profile["slug"])
            self.assertEqual(profile, targets.profile(profile["name"]))
        self.assertIn(".tsx", targets.SOURCE_SUFFIXES)
        self.assertEqual("JavaScript", targets.profile("JS")["name"])

    def test_types(self):
        for target, kind, spelling in [
            ("go", "Map[text, List[integer]]", "map[string][]int64"),
            ("go", "Array[uint8, 4]", "[4]uint8"),
            ("go", "Set[text]", "map[string]struct{}"),
            ("typescript", "Tensor[int32, H, W]", "Array<Array<number>>"),
            ("ts", "Optional[Pair[integer, text]]", "[number, string] | null"),
            ("java", "List[integer]", "List<Long>"),
            ("csharp", "Map[text, integer]", "Dictionary<string, long>"),
            ("julia", "List[text]", "Vector{String}"),
            ("python", "List[integer]", "list[int]"),
        ]:
            self.assertEqual(targets.spell_type(parse_type(kind), target), spelling)

    def test_local_settings(self):
        languages = {"demo": {"extension": ".demo", "aliases": ["dm"], "name": "Demo",
                              "types": {"integer": "Num", "List": "Seq({0})"}}}
        settings = targets.profile("DM", languages, {"types": {"integer": "Whole"}})
        self.assertEqual(targets.spell_type(parse_type("List[integer]"), settings), "Seq(Whole)")
        self.assertEqual(targets.profile("Demo", languages)["types"]["integer"], "Num")
        with self.assertRaisesRegex(ValueError, "No backend"):
            targets.profile("Demo")
        js = targets.profile("js")
        js["types"]["integer"] = "changed"
        self.assertEqual(targets.profile("js")["types"]["integer"], "number")

    def test_json_protocol(self):
        for slug in ("c", "perl", "go", "java"):
            settings = targets.profile(slug, options={"protocol": "json"})
            self.assertEqual(targets.describe(settings)["examples"], "json")
            self.assertTrue(settings["run"])
        for target, options in (("css", {"protocol": "json"}), ("perl", {"protocol": "other"}),
                                ("perl", {"protocol": "json", "test": ["runner"]})):
            with self.assertRaisesRegex(ValueError, "protocol"):
                targets.profile(target, options=options)

    def test_invalid_settings(self):
        for values in ({"extension": "../d"}, {"aliases": ["js"]}, {"name": "Python"},
                       {"test": "do something"}, {"output": "../{stem}.o"}, {"check": ["{source.foo}"]},
                       {"test": ["run", "{missing}"]}, {"types": {"List": "{1}"}}, {"buil": []}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                targets.profiles({"demo": {"extension": ".d", **values}})
        with self.assertRaises(ValueError):
            targets.profiles({"../demo": {"extension": ".d"}})

    def test_offline_checks(self):
        with patch("subprocess.run", side_effect=AssertionError("offline")):
            settings = targets.profile("js", options={"check": ["missing-checker-for-test"]})
            self.assertIn("missing-checker-for-test", targets.describe(settings)["missing"])
            targets.check_source("function f(a,b) {return a+b} export {f as sum}", sample(), settings)
            targets.check_source("export const sum = (a,b) => a+b", sample(), settings)
            for code in ("", "// export function sum() {}", 'const t = "export function sum() {}"',
                         "export function sum() {} export const helper = 0", "export * from './other.js'"):
                with self.subTest(code=code), self.assertRaises(ValueError):
                    targets.check_source(code, sample(), settings)


class StagingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="promptc language ")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def source(self, name, content):
        file = self.folder / name
        file.write_text(content, encoding="utf-8")
        return file

    def test_external_runner(self):
        source = self.source("module;echo.sh", "sum() { :; }")
        runner = self.source("adapter.py", """
import json
from pathlib import Path
import sys
assert Path(sys.argv[1]).name == "module;echo.sh"
assert sys.argv[2] == "; touch unsafely"
assert json.load(sys.stdin)["functions"]["sum"]["examples"][0]["expect"]["result"] == 5
print(json.dumps({"passed": 1}))
""")
        check = [sys.executable, "-c", "pass"]
        test = [sys.executable, "{workspace}/" + runner.name, "{source}", "; touch unsafely"]
        settings = targets.profile("demo", {"demo": {"extension": ".demo", "check": check, "test": test}})
        targets.test(source, sample(), settings, workspace=self.folder)
        self.assertFalse((self.folder / "unsafely").exists())
        for command in ("pass", "print('invalid')", "print('{0}')", "print('[]')", "raise RuntimeError('oops')"):
            settings["test"] = [sys.executable, "-c", command.format(json.dumps({"passed": 0})).replace(
                "{", "{{").replace("}", "}}")]
            with self.subTest(command=command), self.assertRaises(ValueError):
                targets.test(source, sample(), settings)

    def test_json_request(self):
        source = self.source("echo.py", """
import json
import sys
request = json.load(sys.stdin)
assert request["function"] == "twice"
print(json.dumps({"result": request["inputs"]["n"] * 2}))
""")
        config = {"echo": {"extension": ".py", "protocol": "json",
                           "check": [sys.executable, "-m", "py_compile", "{source}"],
                           "run": [sys.executable, "{source}"]}}
        settings = targets.profile("echo", config)
        targets.build(source, {}, settings)
        request = json.dumps({"function": "twice", "inputs": {"n": 21}})
        self.assertEqual(json.loads(targets.request(source, settings, request)), {"result": 42})

    def test_execution_errors(self):
        source = self.source("demo.sh", "sum() { :; }")
        settings = targets.profile("bash")
        with self.assertRaisesRegex(ValueError, "untested examples"):
            targets.test(source, sample(), settings)
        settings["check"] = []
        with self.assertRaisesRegex(ValueError, "check or build"):
            targets.build(source, {}, settings)
        settings["build"] = ["promptc-deliberately-missing-tool"]
        with self.assertRaisesRegex(ValueError, "cannot run"):
            targets.build(source, {}, settings)
        settings.update(build=[sys.executable, "-c", "pass"], output="{stem}.out")
        with self.assertRaisesRegex(ValueError, "Missing build output"):
            targets.build(source, {}, settings)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_javascript_examples(self):
        js = targets.profile("js")
        self.source("lib.js", "export const add = (a, b) => a + b")
        source = self.source("math.js", "import {add} from './lib.js'; export const sum = add")
        targets.test(source, sample(), js)
        with self.assertRaisesRegex(ValueError, "sum example 1"):
            targets.test(source, sample(6), js)
        tree = sample()
        del tree["functions"]["sum"]["examples"][0]["given"]["b"]
        tree["defaults"] = {"sum": {"b": 3}}
        targets.test(source, tree, js)
        self.source("math.js", "export function sum(")
        with self.assertRaisesRegex(ValueError, "check"):
            targets.build(source, tree, js)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_javascript_methods_and_mutation(self):
        js = targets.profile("js")
        tree = {"functions": {"inc": {"inputs": {"item": "Record"},
                                      "examples": [{"given": {"x": 2},
                                                    "expect": {"after.item.x": 3, "x": 3}}]}},
                "classes": {"Counter": {"methods": {"next": {"inputs": {}}},
                                        "examples": [{"given": {"calls": [["next"], ["next"]]},
                                                      "expect": {"results": [1, 2]}}]}}}
        source = self.source("inc.js", """
export class Counter { n = 0; next() {return ++this.n} }
export function inc(item) {item.x++; return item}
""")
        targets.test(source, tree, js)
        tree["functions"]["inc"]["pure"] = True
        with self.assertRaisesRegex(ValueError, "modified borrowed"):
            targets.test(source, tree, js)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_main_only_on_run(self):
        js = targets.profile("js")
        tree = {"functions": {"main": {"inputs": {}, "examples": []}}}
        source = self.source("entry.js", """
import {appendFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
export function main(arg) { appendFileSync('called', arg) }
if (import.meta.url === pathToFileURL(process.argv[1]).href) main('twice')
""")
        targets.test(source, tree, js)
        output = self.folder / "called"
        self.assertFalse(output.exists())
        targets.run(source, tree, js, ["once"])
        self.assertEqual(output.read_text(), "once")

    @unittest.skipUnless(shutil.which("tsc") and shutil.which("node"), "TypeScript or Node unavailable")
    def test_typescript_examples(self):
        self.source("add.ts", "export function add(a:number,b:number):number {return a+b}")
        source = self.source("math.ts", 'import {add} from "./add.js";\n'
                                       'export function sum(a:number,b:number):number {return add(a,b)}')
        targets.test(source, sample(), targets.profile("ts"))

    @unittest.skipUnless(shutil.which("perl"), "Perl unavailable")
    def test_perl(self):
        source = self.source("demo.pl", "sub sum { return $_[0]+$_[1]; } die if sum(2,3) != 5;")
        targets.run(source, {}, targets.profile("perl"))

    @unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
    def test_c(self):
        source = self.source("demo.c", "int sum(int a, int b) {return a+b;}")
        output = targets.build(source, sample(), targets.profile("c"))
        self.assertGreater(output.stat().st_size, 0)
        source.write_text("int main() {return 0;}", encoding="utf-8")
        targets.run(source, {}, targets.profile("c", options={"protocol": "json"}))

    @unittest.skipUnless(shutil.which("go"), "Go unavailable")
    def test_go(self):
        result = subprocess.run(["go", "version"], capture_output=True, timeout=5)
        if result.returncode or not result.stdout.startswith(b"go version go"):
            self.skipTest("go executable is not the Go compiler")
        source = self.source("demo.go", "package main\nfunc main() {}\n")
        targets.run(source, {}, targets.profile("go"))


if __name__ == "__main__":
    unittest.main()
