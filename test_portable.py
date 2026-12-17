"""Portable syntax, isolated compilation snapshots and ordinary clients of the STL."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parent
CPP = shutil.which(os.environ.get("CXX", "g++"))
RUST = shutil.which(os.environ.get("RUSTC", "rustc"))
LANGUAGES = "Language: Python, Rust, C++\n"
TYPES = """Module: library

Public Class Lookup[Key, Value]:
  Behavior:
    Associate a key with a value.
  Methods:
    put(pair: Pair[Key, Value], label: text) -> none
    Pure get(key: Key) -> Optional[Value]

Public Class Request[Element]:
  Fields:
    jobs: stl.Queue[Pair[text, Element]]
    note: a short explanation for the reader

Public Pure Function get[Element]:
  Inputs:
    request: Request[Element]
  Returns: Optional[Element]
  Behavior:
    Look at the first job without removing it.
"""


class TemporaryDriver(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.driver = ROOT / "promptc.py"
        self.src = self.project / "client.prompt"

    def cli(self, action, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-B", str(self.driver), action, *args],
            cwd=self.project, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode == 0, ok, (action, result.stdout, result.stderr))
        return result.stdout if ok else result.stderr


class PortableDriverTests(TemporaryDriver):
    def test_generics_and_method_scope(self):
        self.src.write_text(LANGUAGES + TYPES)
        ast = json.loads(self.cli("ast", self.src))
        self.assertNotIn("language", ast)
        self.assertNotIn("targets", ast)
        self.assertEqual(ast["module"], "library")
        self.assertEqual(ast["classes"]["Request"]["parameters"], ["Element"])
        self.assertEqual(ast["classes"]["Request"]["fields"]["note"], "a short explanation for the reader")
        lookup = ast["classes"]["Lookup"]
        self.assertEqual(lookup["parameters"], ["Key", "Value"])
        self.assertEqual(lookup["methods"]["put"]["inputs"], {"pair": "Pair[Key, Value]", "label": "text"})
        self.assertNotIn("pure", lookup["methods"]["put"])
        self.assertEqual(lookup["methods"]["get"], {
            "inputs": {"key": "Key"}, "returns": "Optional[Value]", "pure": True,
        })
        self.assertEqual(ast["functions"]["get"]["parameters"], ["Element"])
        ref = ast["type_refs"]["stl.Queue[Pair[text, Element]]"]
        self.assertEqual(ref["name"], "stl.Queue")
        self.assertEqual(ref["arguments"], [{"name": "Pair", "arguments": [
            {"name": "text", "arguments": []}, {"name": "Element", "arguments": []},
        ]}])
        for flag in ("rust", "cpp", "C++"):
            selected = json.loads(self.cli("ast", self.src, "--target", flag))
            self.assertEqual(selected, ast)
        self.src.write_text(TYPES)
        self.assertEqual(json.loads(self.cli("ast", self.src)), ast)

    def test_pure_method_examples_protect_the_receiver_and_console(self):
        self.src.write_text("""Language: Python
Public Class Box[Element]:
  Behavior:
    Store one item. Read it without changing the box.
  Methods:
    put(value: Element) -> none
    Pure get() -> Element
  Examples:
    Given:
      type: "Box[integer]"
      calls: [["put", 7], ["get"]]
    Expect:
      results: [null, 7]
""")
        implementation = """import sys
class Box:
    def put(self, value):
        self.value = value

    def get(self):
        return self.value
"""
        path = self.src.with_suffix(".py")
        path.write_text(implementation)
        self.assertIn("Passed 1 examples", self.cli("test", self.src))
        for effect in ("self.value = 7", "print(self.value)", "getattr(sys, 'stdout').write('oops')"):
            path.write_text(implementation.replace("return self.value", effect + "\n        return self.value"))
            self.assertIn("Pure Function", self.cli("test", self.src, ok=False))
        path.write_text(implementation.replace("def put(self, value)", "def put(self)"))
        self.assertIn("Box.put", self.cli("test", self.src, ok=False))
        path.write_text(implementation.replace("return self.value", "return 6"))
        self.assertIn("Box example 1", self.cli("test", self.src, ok=False))

    def test_type_rendering(self):
        expression = "stl.BinarySearchTree[text, Queue[Pair[integer, boolean]]]"
        self.assertEqual(self.cli("type", expression).splitlines(), [
            "Python stl.BinarySearchTree[str, stl.Queue[tuple[int, bool]]]",
            "Rust stl::BinarySearchTree<String, stl::Queue<(i64, bool)>>",
            "C++ promptc::BinarySearchTree<std::string, promptc::Queue<std::pair<std::int64_t, bool>>>",
        ])
        self.assertEqual(self.cli("type", "Optional[List[text]]", "--target", "rust").strip(),
                         "Rust Option<Vec<String>>")

    def test_invalid_declarations_and_unsupported_target(self):
        for expression in ("stl.Queue[text, integer]", "BinarySearchTree[text]", "List[Pair[integer]]",
                           "Queue[integer[boolean]]", "Queue[]", "List[Queue[text]"):
            with self.subTest(expression=expression):
                self.cli("type", expression, ok=False)
        for source in ("Language: Rust, Rust", "Language: C",
                       LANGUAGES + TYPES.replace("Pair[Key, Value]", "Pair[Key]"),
                       LANGUAGES + TYPES.replace("Lookup[Key, Value]", "Lookup[Key, Key]"),
                       LANGUAGES + TYPES.replace("Pure get(key: Key)", "Pure put(key: Key)")):
            with self.subTest(source=source):
                self.src.write_text(source)
                self.cli("ast", self.src, ok=False)
        self.src.write_text("Language: Python\n")
        self.assertIn("not declared", self.cli("ast", self.src, "--target", "cpp", ok=False))

    @unittest.skipUnless(CPP, "needs a C++17 compiler")
    def test_examples_must_not_silently_pass_without_a_native_runner(self):
        self.src.write_text("""Language: C++
Public Function main:
  Inputs:
  Returns: integer
  Behavior:
    Return zero.
  Examples:
    Given:
    Expect:
      result: 0
""")
        self.src.with_suffix(".cpp").write_text("int main() { return 0; }\n")
        self.assertIn(".native.py", self.cli("accept-authored", self.src, ok=False))
        self.assertFalse(self.src.with_suffix(".cpp.lock.json").exists())

    @unittest.skipUnless(CPP and RUST, "needs both Rust and C++17 compilers")
    def test_target_locks_and_failed_native_regeneration(self):
        self.src.write_text(LANGUAGES + "Module: library\n")
        for suffix, contents in ((".py", "VALUE = 1"), (".rs", "pub const VALUE: i64 = 1;"),
                                 (".hpp", "inline constexpr int VALUE = 1;")):
            self.src.with_suffix(suffix).write_text(contents)
        self.cli("accept-authored", self.src, "--target", "all")
        self.cli("verify", self.src, "--target", "all")
        for suffix, target in (("", "Python"), (".rs", "Rust"), (".hpp", "C++")):
            lock = self.src.with_suffix(suffix + ".lock.json")
            self.assertEqual(json.loads(lock.read_bytes())["target"], target)
        fixture = self.project / "candidate.txt"
        for flag, suffix, code in (("rust", ".rs", "pub const VALUE: i64 = 2;"),
                                   ("cpp", ".hpp", "inline constexpr int VALUE = 2;")):
            with self.subTest(target=flag):
                fixture.write_text(code)
                args = ("regenerate", self.src, "--target", flag, "--fixture", fixture)
                self.cli(*args)
                out, lock = self.src.with_suffix(suffix), self.src.with_suffix(suffix + ".lock.json")
                before = out.read_bytes(), lock.read_bytes()
                self.assertEqual(out.read_text(), code)
                fixture.write_text("not a valid program!")
                self.cli(*args, ok=False)
                self.assertEqual((out.read_bytes(), lock.read_bytes()), before)
        self.cli("verify", self.src, "--target", "all")
        self.src.with_suffix(".rs").write_text("pub const VALUE: i64 = 3;")
        self.assertIn("Stale snapshot", self.cli("verify", self.src, "--target", "all", ok=False))
        self.cli("verify", self.src, "--target", "cpp")
        self.cli("verify", self.src)  # First declared target remains Python.

    @unittest.skipUnless(CPP and RUST, "needs both Rust and C++17 compilers")
    def test_stl_clients_pin_the_requested_language(self):
        # Exercise the bundled fallback without depending on the current distribution's locks.
        for module in ROOT.glob("*.py"):
            shutil.copy(module, self.project)
        self.driver = self.project / "promptc.py"
        library = self.project / "stl"
        library.mkdir()
        (library / "stl.prompt").write_text(LANGUAGES + """Module: library
Public Class Queue[Element]:
  Behavior:
    Remove items in arrival order.
  Methods:
    enqueue(value: Element) -> none
    dequeue() -> Optional[Element]
""")
        (library / "stl.py").write_text("""from collections import deque
class Queue(deque):
    def enqueue(self, value):
        self.append(value)
    def dequeue(self):
        return self.popleft() if self else None
""")
        (library / "stl.rs").write_text("""use std::collections::VecDeque;
pub struct Queue<T>(VecDeque<T>);
impl<T> Queue<T> {
    pub fn new() -> Self { Self(VecDeque::new()) }
    pub fn enqueue(&mut self, value: T) { self.0.push_back(value); }
    pub fn dequeue(&mut self) -> Option<T> { self.0.pop_front() }
}
""")
        (library / "stl.hpp").write_text("""#include <optional>
#include <queue>
namespace promptc {
template<class T> struct Queue {
    std::queue<T> data;
    void enqueue(T value) { data.push(value); }
    std::optional<T> dequeue() {
        if (data.empty()) return std::nullopt;
        auto value = data.front();
        data.pop();
        return value;
    }
};
}
""")
        self.cli("accept-authored", library / "stl.prompt", "--target", "all")
        self.src.write_text(LANGUAGES + "Uses: stl\n")
        self.src.with_suffix(".py").write_text("""import stl
queue = stl.Queue[int]()
queue.enqueue(42)
assert queue.dequeue() == 42
""")
        self.src.with_suffix(".rules.py").write_text("""import runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).parent))
runpy.run_path(sys.argv[1])
""")
        self.src.with_suffix(".rs").write_text("""mod stl;
fn main() {
    let mut queue = stl::Queue::<i64>::new();
    queue.enqueue(42);
    assert_eq!(queue.dequeue(), Some(42));
}
""")
        self.src.with_suffix(".cpp").write_text("""#include "stl.hpp"
int main() {
    promptc::Queue<int> queue;
    queue.enqueue(42);
    return queue.dequeue() == 42 ? 0 : 1;
}
""")
        self.cli("accept-authored", self.src, "--target", "all")
        self.cli("build", self.src, "--target", "all")
        for out, dep in (("", ""), (".rs", ".rs"), (".cpp", ".hpp")):
            client = json.loads(self.src.with_suffix(out + ".lock.json").read_bytes())
            digest = hashlib.sha256((library / ("stl" + dep + ".lock.json")).read_bytes()).hexdigest()
            self.assertEqual(client["dependency_locks_sha256"], {"stl": digest})
        py = self.project / "build" / "python" / "client.py"
        subprocess.run([sys.executable, "-B", str(py)], cwd=self.project, check=True, timeout=5)
        for target in ("rust", "cpp"):
            exe = self.project / "build" / target / ("client.exe" if os.name == "nt" else "client")
            subprocess.run([str(exe)], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
