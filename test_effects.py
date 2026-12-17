"""Explicit ownership, mutation, I/O permissions and generic trait conformance."""
import ast
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import promptc
from promptc_api import check_python_api, interface, public_members
from promptc_effects import call_checked, check_effects, guidance, parameter_type, split_mode
from promptc_language import imports_for, surface
from promptc_native_api import check_native
from promptc_types import validate


DAMAGE = """Public Class Player:
  Fields:
    health: integer
    gold: integer
    Property alive: boolean

Public Function apply_damage:
  Inputs:
    player: Player
    amount: integer
  Modifies:
    player.health
  Returns: none
  Behavior:
    Reduce health by amount, stopping at zero. Preserve gold.
  Examples:
    Given:
      player: {"health":9,"gold":15}
      amount: 4
    Expect:
      after.player.health: 5
      after.player.gold: 15
      result: null
"""

IMPL = """from dataclasses import dataclass
@dataclass
class Player:
    health: int
    gold: int

    @property
    def alive(self):
        return self.health > 0

def apply_damage(player, amount):
    player.health = max(0, player.health - amount)
"""

STORAGE = """Public Function save:
  Inputs:
    Borrow state: List[integer]
    destination: Path
  Returns: none
  Effects:
    Write destination
  Behavior:
    Store a snapshot of state.
"""

TRAIT = """Module: library
Public Trait Store[Key, Value]:
  Behavior:
    Associate each key with its most recent value.
  Methods:
    put(Borrow key: Key, Take value: Value) -> none
    Pure find(key: Key) -> Optional[Value]
"""

TABLE = """Public Class Table[Element]:
  Implements: Store[text, List[Element]]
  Methods:
    put(Borrow key: text, Take value: List[Element]) -> none
    Pure find(key: text) -> Optional[List[Element]]
"""


def contract(text, **deps):
    tree = promptc.parse(text)
    saved = deepcopy(tree)
    validate(tree, deps, promptc.parse_type)
    assert saved == tree
    return tree


def body(params, extra="", kind="Function"):
    return f"""Public {kind} update:
  Inputs:
    {params}
{extra}
  Returns: none
  Behavior:
    Update the requested entries.
"""


class OwnershipTests(unittest.TestCase):
    def test_modes_and_mutation_paths(self):
        fn = contract(DAMAGE)["functions"]["apply_damage"]
        self.assertEqual(fn["ownership"], {"player": "mutate", "amount": "borrow"})
        self.assertEqual(fn["modifies"], ["player.health"])
        self.assertEqual(fn["inputs"], {"player": "Player", "amount": "integer"})
        tree = contract(body("Borrow key: text\n    Mutate data: List[text]\n    Take flags: Set[text]"))
        self.assertEqual(tree["functions"]["update"]["ownership"],
                         {"key": "borrow", "data": "mutate", "flags": "take"})
        self.assertNotIn("ownership", contract(body("data: List[text]"))["functions"]["update"])
        self.assertEqual(contract(STORAGE)["functions"]["save"]["effects"], ["Write destination"])

    def test_nested_writable_members_and_module_variables(self):
        nested = """Public Class Box[T]:
  Fields:
    item: T
Public Class State:
  Fields:
    score: integer
Private Variable stats: Box[State]
"""
        contract(nested + body("game: Box[State]", "  Modifies: game.item.score, stats.item.score"))
        for path in ("missing", "game.unknown", "game.item.missing", "stats.item.score.unknown"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, path):
                contract(nested + body("game: Box[State]", "  Modifies: " + path))
        with self.assertRaisesRegex(ValueError, "read-only"):
            contract(DAMAGE.replace("player.health", "player.alive", 1))
        with self.assertRaisesRegex(ValueError, "expected integer"):
            contract(DAMAGE.replace("after.player.health: 5", "after.player.health: false"))
        with self.assertRaisesRegex(ValueError, "unknown input"):
            contract(DAMAGE.replace("after.player.", "after.foe."))

    def test_reject_conflicting_declarations(self):
        for inputs, extra, kind, diagnostic in (
            ("Borrow x: integer", "  Modifies: x", "Function", "conflicts"),
            ("Take x: integer", "  Modifies: x", "Function", "conflicts"),
            ("x: integer", "  Modifies: x..y", "Function", "Invalid Modifies"),
            ("x: integer", "  Modifies: x, x", "Function", "distinct"),
            ("x: integer", "  Effects: Write output\n  Effects: Read input", "Function", "Duplicate"),
            ("Mutate x: Reference[integer]", "", "Function", "read-only"),
            ("Take x: View[integer]", "", "Function", "read-only"),
            ("Mutate x: integer", "", "Pure Function", "Pure"),
            ("Take x: integer", "", "Pure Function", "Pure"),
            ("x: integer", "  Modifies: x", "Pure Function", "Pure"),
            ("x: integer", "  Effects: Read input", "Pure Function", "Pure"),
        ):
            with self.subTest(inputs=inputs, extra=extra), self.assertRaisesRegex(ValueError, diagnostic):
                contract(body(inputs, extra, kind))
        contract(body("Borrow value: integer", kind="Pure Function"))

    def test_backend_mapping(self):
        tree = contract(DAMAGE)
        for target, spelling in (("Python", "Player"), ("Rust", "&mut Player"), ("C++", "Player&")):
            self.assertIn(f"(mutate) uses {spelling}.", guidance(tree, target, promptc.spell_type, promptc.parse_type))
        self.assertEqual(split_mode("Take Buffer[int32]"), ("take", "Buffer[int32]"))
        self.assertEqual(parameter_type("Player", "borrow", "C++"), "const Player&")
        self.assertEqual(parameter_type("Player", "take", "Rust"), "Player")
        self.assertEqual(parameter_type("Vec<i32>", "borrow", "Rust"), "&Vec<i32>")

    def test_python_direct_writes_and_transitive_updates(self):
        tree = contract(DAMAGE)
        check_effects(ast.parse(IMPL), tree, "game.py", {})
        for update in ("player.gold = 0", "other = player\n    other.gold += 1",
                       "setattr(player, 'gold', 1)", "del player.gold", "print(player)"):
            code = IMPL + "    " + update + "\n"
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, "game.py:.*apply_damage"):
                check_effects(ast.parse(code), tree, "game.py", {})
        app = contract(body("Borrow data: List[integer]"))
        lib = contract(body("Mutate data: List[integer]"))
        with self.assertRaisesRegex(ValueError, "write to data"):
            check_effects(ast.parse("import lib as api\ndef update(data): api.update(data)"),
                          app, "app.py", {"lib": lib})

    def test_file_effects(self):
        tree = contract(STORAGE)
        def check(code):
            check_effects(ast.parse("def save(state, destination): " + code), tree, "io.py", {})
        check("open(destination, 'w').write(str(state))")
        check("Path(destination).write_text(str(state))")
        for call in ("state.append(5)", "input()", "open(destination)", "Path(destination).read_text()",
                     "print(state)", "open('other', 'w')"):
            with self.subTest(call=call), self.assertRaisesRegex(ValueError, "io.py:1"):
                check(call)

    def test_transfer(self):
        tree = contract(body("Take data: List[int32]"))
        code = ast.parse("import lib\ndef update(data):\n    lib.update(data)\n    return len(data)")
        with self.assertRaisesRegex(ValueError, "after ownership transfer"):
            check_effects(code, tree, "app.py", {"lib": tree})
        with self.assertRaisesRegex(ValueError, "cannot transfer"):
            check_effects(code, contract(body("Borrow data: List[int32]")), "app.py", {"lib": tree})
        local = ast.parse("import lib\ndef update(data):\n    x = []\n    lib.update(x)\n    return len(x)")
        with self.assertRaisesRegex(ValueError, "after ownership transfer"):
            check_effects(local, tree, "app.py", {"lib": tree})
        check_effects(ast.parse("def helper(): pass\ndef update(data): helper()"), tree, "app.py", {})

    def test_example_checks_mutation_and_postconditions(self):
        tree = contract(DAMAGE)
        fn = tree["functions"]["apply_damage"]
        player = {"health": 9, "gold": 15}
        def bad_update(player, amount):
            player["gold"] -= amount
        with self.assertRaisesRegex(ValueError, "player.gold"):
            call_checked(promptc._call_example, bad_update, [player, 4], fn)
        with TemporaryDirectory() as folder:
            path = Path(folder, "game.py")
            path.write_text(IMPL)
            promptc._run_examples(tree, path)
            path.write_text(IMPL.replace(" - amount", " - 1"))
            with self.assertRaisesRegex(ValueError, "after.player.health"):
                promptc._run_examples(tree, path)
            path.write_text(IMPL + "    vars(player)['gold'] = 0\n")
            with self.assertRaisesRegex(ValueError, "protected input player.gold"):
                promptc._run_examples(tree, path)


class TraitTests(unittest.TestCase):
    def test_generic_trait_and_member_access(self):
        tree = contract(TRAIT + TABLE)
        self.assertEqual(tree["classes"]["Table"]["implements"], ["Store[text, List[Element]]"])
        self.assertEqual(public_members(tree, "Store"), {"find", "put"})
        self.assertIn("typing.Protocol", guidance(tree, "Python", promptc.spell_type, promptc.parse_type))
        contract(TRAIT + body("store: Store[integer, text]"))
        with self.assertRaisesRegex(ValueError, "duplicate|Duplicate"):
            contract(TRAIT + "Public Class Store:")
        with self.assertRaisesRegex(ValueError, "Public"):
            contract(TRAIT.replace("Public Trait", "Trait"))

    def test_class_must_implement_its_claimed_traits(self):
        for before, after, error in (
            ("Pure find", "Pure get", "missing method"),
            ("Pure find", "find", "Pure"),
            ("Take value", "Borrow value", "ownership"),
            ("Optional[List[Element]]", "List[Element]", "signature"),
            ("key: text", "key: integer", "signature"),
            ("Store[text, List[Element]]", "Store[integer]", "expects 2"),
            ("Store[text, List[Element]]", "List[integer]", "expected a trait"),
        ):
            with self.subTest(after=after), self.assertRaisesRegex(ValueError, error):
                contract(TRAIT + TABLE.replace(before, after))

    def test_imported_and_reexported_traits(self):
        provider = contract(TRAIT)
        facade = contract("Module: library\nUses: db\nExports: Store", db=provider)
        published = surface(interface(facade, {"db": provider}))
        contract(TABLE.replace("Store[", "api.Store["), api=published)
        private = contract(TRAIT.replace("Public Trait", "Private Trait"))
        consumer = promptc.parse("Uses:\n  db: Store")
        with self.assertRaisesRegex(ValueError, "private"):
            imports_for(consumer, {"db": private})

    def test_language_interfaces(self):
        tree = contract(TRAIT)
        python = "class Store:\n    def put(self,key,value): ...\n    def find(self,key): ..."
        check_python_api(ast.parse(python), tree, {}, "store.py")
        for code in ("", python.replace("find", "get"), python.replace("key,value", "key")):
            with self.assertRaisesRegex(ValueError, "trait"):
                check_python_api(ast.parse(code), tree, {}, "store.py")
        for language, code in (("Rust", b"pub trait Store<K, V> {}"),
                               ("C++", b"template<class T> concept Store = requires(T t) { t.find(); };"),
                               ("C++", b"template<class K, class V> class Store {};")):
            check_native(code, tree, {}, language, "store")
            with self.assertRaisesRegex(ValueError, "missing public trait"):
                check_native(code.replace(b"Store", b"Other"), tree, {}, language, "store")
