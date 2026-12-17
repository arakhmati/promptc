"""Exercise a provider, its client and the published Python module through the CLI."""

import ast
import json
import subprocess
import sys
import unittest

from promptc_api import check_python_api, interface, public_names
from test_portable import TemporaryDriver


PROVIDER = """Module: library
Public Variable count: integer = 0
Public Constant LIMIT: integer = 5

Public Class Ticket:
  Fields:
    number: integer
    Property valid: boolean

Public Class Counter:
  Fields:
    value: integer = 0
  Behavior:
    Start at zero and add each increment to the current value.
  Methods:
    add(amount: integer) -> none
    Pure read() -> integer

Private Pure Function clamp:
  Inputs:
    number: integer
  Returns: integer
  Behavior:
    Return the smaller of number and LIMIT.

Public Pure Function issue:
  Inputs:
    number: integer
    step: integer = 1
  Returns: Ticket
  Behavior:
    Add the step to the number, stopping at LIMIT.
  Examples:
    Given:
      number: 3
    Expect:
      number: 4
      valid: true
"""

IMPLEMENTATION = """from dataclasses import dataclass

count: int = 0
LIMIT = 5
cache = {}

def clamp(number):
    return min(number, LIMIT)

@dataclass(frozen=True)
class Ticket:
    number: int

    @property
    def valid(self):
        return 0 < self.number <= LIMIT

    def serial(self):
        return str(self.number)

@dataclass
class Counter:
    value: int = 0

    def add(self, amount):
        self.value += amount

    def read(self):
        return self.value

    def reset(self):
        self.value = 0

def issue(number, step=1):
    return Ticket(clamp(number + step))
"""

CLIENT = """Uses: tickets
Public Function reserve:
  Inputs:
    size: integer
  Returns: integer
  Behavior:
    Reserve up to LIMIT tickets and return the running count.
  Examples:
    Given:
      size: 8
    Expect:
      result: 5
"""

CALLER = """import tickets as api
from tickets import issue as make_ticket

def reserve(size):
    counter = api.Counter()
    ticket = make_ticket(size, 0)
    if ticket.valid:
        counter.add(ticket.number)
    api.count += counter.read()
    return api.count
"""


class SourceApiTests(unittest.TestCase):
    def test_class_fields_may_be_initialized_inside_a_constructor(self):
        api = {"classes": {"Number": {"fields": {"value": "integer"}}}}
        code = "class Number:\n    def __init__(self, x):\n        self.value = x\n        self.extra = 3"
        check_python_api(ast.parse(code), api, {}, "numbers")
        with self.assertRaisesRegex(ValueError, "Number.value: expected integer"):
            check_python_api(ast.parse(code.replace("= x", "= 'bad'")), api, {}, "numbers")
        with self.assertRaisesRegex(ValueError, "numbers.Number.extra is private"):
            check_python_api(ast.parse("import numbers\nnumbers.Number(2).extra"), {}, {"numbers": api}, "client")

    def test_public_class_and_variant_reexports(self):
        provider = {
            "classes": {"Ticket": {"fields": {"number": "integer"}, "properties": {"valid": "boolean"}}},
            "defaults": {"Ticket": {"number": 1}},
            "variants": {"Lookup": {"parameters": ["T"], "cases": {"Found": "T", "Missing": "none"}}},
            "functions": {"secretary": {}},
        }
        facade = interface({"exports": ["Ticket", "Lookup"]}, {"tickets": provider})
        self.assertEqual(public_names(facade), {"Ticket", "Lookup"})
        self.assertEqual(facade["defaults"]["Ticket"]["number"], 1)
        self.assertIn("Missing", facade["variants"]["Lookup"]["cases"])
        prefix = "from api import Lookup as Result, Ticket\n"
        check_python_api(ast.parse(prefix + "Result.Found(Ticket(1).number)"), {}, {"api": facade}, "client")
        for suffix, error in (
            ("Result.Other(1)", "api.Lookup.Other is private"),
            ("from api import Found", "api.Found is private"),
            ("t = Ticket(1)\nt.valid = False", "api.Ticket.valid is not a writable public field"),
        ):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, error):
                check_python_api(ast.parse(prefix + suffix), {}, {"api": facade}, "client")

    def test_python_variant_name_must_exist(self):
        tree = {"variants": {"Result": {"cases": {"Yes": "integer", "No": "none"}}}}
        for src in ("class Result(dict): pass", "Result = dict[str, int | None]"):
            check_python_api(ast.parse(src), tree, {}, "provider")
        with self.assertRaisesRegex(ValueError, "missing public variant.*Result"):
            check_python_api(ast.parse("class Other: pass"), tree, {}, "provider")

    def test_binding_positional_arguments(self):
        deps = {"fast": {"functions": {"twice": {
            "inputs": {"n": "integer"}, "returns": "integer", "positional_only": True,
        }}}}
        check_python_api(ast.parse("import fast\nfast.twice(2)"), {}, deps, "caller")
        with self.assertRaisesRegex(ValueError, "fast.twice takes positional arguments only"):
            check_python_api(ast.parse("from fast import twice as f\nf(n=2)"), {}, deps, "caller")


class PublicApiTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        (self.project / "promptc.toml").write_text('[build]\ntargets = ["python"]\n')
        self.src = self.project / "src/client.prompt"
        self.src.parent.mkdir()
        self.provider = self.src.with_name("tickets.prompt")
        self.provider.write_text(PROVIDER)
        self.src.write_text(CLIENT)
        self.generated = self.project / "generated/python"

    def accept_provider(self):
        self.generated.mkdir(parents=True)
        (self.generated / "tickets.py").write_text(IMPLEMENTATION)
        self.assertIn("Passed 1 example", self.cli("accept-authored", self.provider))

    def test_check_types_without_generated_files(self):
        tree = json.loads(self.cli("ast", self.provider))
        self.assertNotIn("language", tree)
        self.assertEqual(tree["defaults"]["issue"], {"step": 1})
        self.assertEqual(tree["classes"]["Counter"]["fields"], {"value": "integer"})
        self.assertEqual(tree["classes"]["Ticket"]["properties"], {"valid": "boolean"})
        self.assertIn("Ticket", self.cli("check", self.provider))
        self.src.write_text("Uses: tickets\nPublic Class Order:\n  Fields:\n"
                            "    first: tickets.Ticket\n    tally: Counter\n")
        self.cli("check", self.src)
        for kind in ("tickets.Missing", "tickets.Ticket[integer]", "unknown"):
            with self.subTest(kind=kind):
                self.src.write_text(f"Uses: tickets\nPublic Variable example: {kind}\n")
                self.assertIn(kind.partition("[")[0].split(".")[-1], self.cli("check", self.src, ok=False))
        self.provider.write_text(PROVIDER.replace("step: integer = 1", "step: integer = false"))
        self.assertIn("expected integer", self.cli("check", self.provider, ok=False))
        self.assertFalse(self.generated.exists())

    def test_plain_type_spellings(self):
        self.assertEqual(self.cli("type", "integer", "--target", "python").strip(), "Python int")
        self.assertEqual(self.cli("type", "text", "--target", "rust").strip(), "Rust String")
        self.assertEqual(self.cli("type", "real", "--target", "cpp").strip(), "C++ double")

    def test_public_calls_mutable_variable_and_runtime_guards(self):
        self.accept_provider()
        (self.generated / "client.py").write_text(CALLER)
        self.assertIn("Passed 1 example", self.cli("accept-authored", self.src))
        self.cli("build", self.src)
        # Test ordinary imports in a fresh interpreter, outside the driver's static checks.
        probe = """
import client
import tickets

assert set(dir(tickets)) == set(tickets.__all__) == {"LIMIT", "count", "Counter", "Ticket", "issue"}
assert client.reserve(10) == tickets.count == 5
tickets.count = 0
assert client.reserve(2) == 2
assert tickets.issue(3).number == 4
for action in (lambda: getattr(tickets, "clamp"), lambda: getattr(tickets, "cache"),
               lambda: setattr(tickets, "LIMIT", 6), lambda: setattr(tickets, "issue", None),
               lambda: delattr(tickets, "count")):
    try:
        action()
    except AttributeError:
        continue
    raise AssertionError("An undeclared operation succeeded")
"""
        subprocess.run([sys.executable, "-B", "-c", probe], cwd=self.project / "build/python",
                       check=True, timeout=15)

    def test_undeclared_imports_and_known_receivers(self):
        self.accept_provider()
        for extra, name in (
            ("from tickets import clamp as cap", "tickets.clamp"),
            ("alias = api\nalias.clamp(3)", "tickets.clamp"),
            ("getattr(api, 'cache')", "tickets.cache"),
            ("from tickets import Counter as C\ncounter = C()\ncounter.reset()", "tickets.Counter.reset"),
            ("counter: api.Counter = api.Counter()\ncounter.reset()", "tickets.Counter.reset"),
            ("getattr(api.Counter(), 'reset')()", "tickets.Counter.reset"),
            ("make_ticket(1).serial()", "tickets.Ticket.serial"),
            ("def read(ticket: api.Ticket):\n    return ticket.serial()", "tickets.Ticket.serial"),
        ):
            with self.subTest(extra=extra):
                (self.generated / "client.py").write_text(CALLER + "\n" + extra)
                error = self.cli("accept-authored", self.src, ok=False)
                self.assertIn(f"{name} is private or undeclared", error)
                self.assertFalse((self.generated / "client.lock.json").exists())

    def test_clients_cannot_replace_constants_or_functions(self):
        self.accept_provider()
        for statement in ("api.LIMIT = 7", "api.LIMIT += 1", "setattr(api, 'LIMIT', 7)", "del api.issue"):
            with self.subTest(statement=statement):
                (self.generated / "client.py").write_text(CALLER + "\n" + statement)
                self.assertIn("not a writable public variable", self.cli("test", self.src, ok=False))

    def test_pure_code_cannot_consult_a_declared_variable(self):
        self.generated.mkdir(parents=True)
        (self.generated / "tickets.py").write_text(
            IMPLEMENTATION.replace("number + step", "number + step + count"))
        self.assertIn("external state count", self.cli("test", self.provider, ok=False))

    def test_provider_must_implement_its_declarations(self):
        self.generated.mkdir(parents=True)
        for old, replacement, diagnostic in (
            ("def issue(number, step=1)", "def issue(number: str, step=1)", "expected integer"),
            ("LIMIT = 5", "", "missing declared value"),
            ("count: int = 0", "", "missing declared value"),
            ("LIMIT = 5", "LIMIT = 6", "Wrong initial value of LIMIT"),
            ("count: int = 0", "count = False", "expected integer, got boolean"),
            ("LIMIT = 5", "LIMIT = 5\nLIMIT = 6", "Reassigned constant LIMIT"),
            ("def valid(", "def hidden(", "Missing public members of Ticket"),
            ("def valid(self):", "def valid(self) -> int:", "expected boolean, got integer"),
            ("number: int", "number: str", "expected integer, got text"),
            ("value: int = 0", "stored: int = 0", "Missing public members of Counter"),
            ("def read(", "def inspect(", "Counter.read"),
            ("def issue(", "def make(", "signature issue"),
        ):
            with self.subTest(old=old, replacement=replacement):
                (self.generated / "tickets.py").write_text(IMPLEMENTATION.replace(old, replacement))
                self.assertIn(diagnostic, self.cli("test", self.provider, ok=False))


if __name__ == "__main__":
    unittest.main()
