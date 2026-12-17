"""Type diagnostics use the parsed prompt alone. No compiler or model is needed."""

from copy import deepcopy
import unittest

from promptc import parse, parse_type
from promptc_types import validate


RECORDS = """Struct Box[T]:
  payload: T
  tag: text = "new"
  next: Optional[Box[T]] = null
  Property count: integer

Struct View:
  box: Box[List[Tuple[integer]]]

Pure Function inspect:
  Inputs:
    item: Box[List[Tuple[integer]]]
  Returns: View
  Behavior:
    Show the contents.
  Examples:
    Given:
      payload: [[1, 2]]
    Expect:
      box.payload: [[1, 2]]
      box.count: 2
      box.next: null
"""

LEDGER = """Class Ledger[Key, Value]:
  Fields:
    entries: List[Pair[Key, Value]] = []
  Behavior:
    Save values by key.
  Methods:
    put(key: Key, value: Value) -> none
    Pure get(key: Key) -> Optional[Value]
    Pure items() -> List[Pair[Key, Value]]
  Examples:
    Given:
      type: "Ledger[text, List[integer]]"
      calls: [["put", "a", [1]], ["get", "z"], ["items"]]
    Expect:
      results: [null, null, [["a", [1]]]]
"""


class TypeTests(unittest.TestCase):
    def check(self, source, **dependencies):
        tree = parse(source)
        before = deepcopy(tree)
        validate(tree, dependencies, parse_type)
        self.assertEqual(tree, before)

    def test_generic_record_shorthand_defaults_and_dotted_properties(self):
        self.check(RECORDS)
        self.check(RECORDS.replace("payload: [[1, 2]]", 'item: {"payload": [[1, 2]]}', 1))
        for old, new, error in (
            ("payload: [[1, 2]]", "payload: [[true]]", "expected integer"),
            ("payload: [[1, 2]]", "tag: 123", "expected text"),
            ("payload: [[1, 2]]", 'tag: "ok"', "missing.*payload"),
            ("payload: [[1, 2]]", "count: 2", "unknown.*count"),
            ('text = "new"', "text = 7", "Box.tag.*expected text"),
            ("box.count: 2", "box.count: false", "box.count.*integer"),
            ("box.next: null", "box.next.payload: [1]", "expected Tuple"),
            ("box.next: null", "box.typo: null", "unknown.*box.typo"),
            ("Property count: integer", "Property count: Typo", "Typo"),
        ):
            with self.subTest(value=new), self.assertRaisesRegex(ValueError, error):
                self.check(RECORDS.replace(old, new, 1))

    def test_public_types_resolve_in_their_declaring_module(self):
        data = parse("""Struct Token:
  id: integer
Struct Entry[T]:
  owner: Token
  item: T
Struct _Hidden:
  secret: text
""")
        source = """Uses: data
Struct Token:
  label: text
Function copy:
  Inputs:
    entry: Entry[Token]
  Returns: data.Entry[Token]
  Behavior:
    Copy the entry.
  Examples:
    Given:
      owner: {"id": 7}
      item: {"label": "x"}
    Expect:
      owner.id: 7
      item.label: "x"
"""
        self.check(source, data=data)
        self.check("Uses: data\nExports: Entry\n", data=data)
        with self.assertRaisesRegex(ValueError, "ambiguous.*Entry"):
            self.check(source.replace("Uses: data", "Uses: data, other"), data=data, other=data)
        for name in ("data._Hidden", "data.Missing", "other.Entry[text]", "Entry", "Entry[text, text]"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name.split("[")[0]):
                self.check(f"Uses: data\nVariable example: {name}", data=data)
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.check("Uses: data\nExports: Missing", data=data)

    def test_method_calls_bind_all_type_parameters(self):
        self.check(LEDGER)
        for old, new, error in (
            ("entries: List", "entries: Misspelled", "Misspelled"),
            (" = []", " = [1]", "expected Pair"),
            ("List[integer]", "List[Missing]", "Missing"),
            ('"put", "a"', '"put", 1', "put.*expected text"),
            ('"put", "a", [1]', '"put", "a"', "expected 2 argument"),
            ('"get", "z"', '"missing", "z"', "unknown method"),
            ("null, null", "1, null", "put.*expected none"),
            ("null, null", "null, false", "get.*expected List"),
            ('[["a", [1]]]', '[["a", [false]]]', "items.*expected integer"),
            ("null, null", "null", "one result per call"),
        ):
            with self.subTest(value=new), self.assertRaisesRegex(ValueError, error):
                self.check(LEDGER.replace(old, new))

    def test_initializers_and_generic_signatures(self):
        self.check("""Constant SCALE: real = 2
Variable names: Map[integer, text] = {"1": "one"}
Variable state: Optional[Tuple[Random]]
Pure Function apply[T]:
  Inputs:
    stream: Iterator[T]
    f: Callable[T, TypeOf[any], T]
    extra: Optional[json] = null
  Returns: List[T]
  Behavior:
    Transform the values.
""")
        for source, error in (
            ("Constant MAX: integer = true", "MAX.*integer"),
            ('Variable names: Map[integer, text] = {"x": "y"}', "expected integer"),
            ('Variable names: Map[text, boolean] = {"x": 0}', "expected boolean"),
            ("Variable item: Pair[real, integer] = [3]", "two items"),
            ("Variable f: Callable", "return type"),
            ("Variable maybe: Optional[Invalid]", "Invalid"),
            ("Variable queue: Queue[integer]", "Queue"),
            ("Struct Box[T]:\n  value: T[integer]", "type parameter"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, error):
                self.check(source)

    def test_function_defaults_and_whole_results(self):
        source = """Function display:
  Inputs:
    prefix: text = "ok"
  Returns: Tuple[boolean]
  Behavior:
    Return a list of flags.
  Examples:
    Given:
    Expect:
      result: [true]
"""
        self.check(source)
        for old, new, error in (
            ('"ok"', "0", "prefix.*expected text"),
            (' = "ok"', "", "missing.*prefix"),
            ("Given:", "Given:\n      other: false", "unknown.*other"),
            ("[true]", "[1]", "result.*expected boolean"),
        ):
            with self.subTest(value=new), self.assertRaisesRegex(ValueError, error):
                self.check(source.replace(old, new))


if __name__ == "__main__":
    unittest.main()
