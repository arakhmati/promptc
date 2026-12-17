"""Type diagnostics use the parsed prompt alone. No compiler or model is needed."""

from copy import deepcopy
import unittest

from promptc import parse, parse_type
from promptc_types import validate


RECORDS = """Public Class Box[T]:
  Fields:
    payload: T
    tag: text = "new"
    next: Optional[Box[T]] = null
    Property count: integer

Public Class View:
  Fields:
    box: Box[List[Tuple[integer]]]

Public Pure Function inspect:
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

LOOKUP = """Public Variant Lookup[Value]:
  Found: Value
  Missing: none

Public Pure Function first:
  Inputs:
    items: List[integer]
  Returns: Lookup[integer]
  Behavior:
    Return the first item when present, otherwise report that it is missing.
  Examples:
    Given:
      items: [42]
    Expect:
      result: {"Found": 42}
    Given:
      items: []
    Expect:
      result: {"Missing": null}
"""

LEDGER = """Public Class Ledger[Key, Value]:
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
        data = parse("""Public Class Token:
  Fields:
    id: integer
Public Class Entry[T]:
  Fields:
    owner: Token
    item: T
Private Class _Hidden:
  Fields:
    secret: text
""")
        source = """Uses: data
Public Class Token:
  Fields:
    label: text
Public Function copy:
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
                self.check(f"Uses: data\nPublic Variable example: {name}", data=data)
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.check("Uses: data\nExports: Missing", data=data)

    def test_variant_results_require_one_typed_case(self):
        self.check(LOOKUP)
        for old, new, error in (
            ('{"Found": 42}', '42', "exactly one case"),
            ('{"Found": 42}', '{}', "exactly one case"),
            ('{"Found": 42}', '{"Found": 42, "Missing": null}', "exactly one case"),
            ('{"Found": 42}', '{"Unknown": 42}', "unknown case Unknown"),
            ('{"Found": 42}', '{"Found": false}', "Found.*expected integer"),
            ('{"Missing": null}', '{"Missing": 0}', "Missing.*expected none"),
            ("Returns: Lookup[integer]", "Returns: Lookup", "Lookup expects 1"),
            ("Returns: Lookup[integer]", "Returns: Lookup[text, text]", "Lookup expects 1"),
            ("Found: Value", "Found: MissingType", "Lookup.Found.*MissingType"),
        ):
            with self.subTest(value=new), self.assertRaisesRegex(ValueError, error):
                self.check(LOOKUP.replace(old, new))

    def test_imported_variant_arguments_and_partial_expectations(self):
        data = parse("""Public Class Token:
  Fields:
    id: integer
Public Variant Result[T]:
  Ok: T
  Error: Token
""")
        source = """Uses: data
Public Class Token:
  Fields:
    label: text
Public Pure Function copy:
  Inputs:
    item: Result[Token]
  Returns: data.Result[Token]
  Behavior:
    Preserve the result.
  Examples:
    Given:
      item: {"Ok": {"label": "a"}}
    Expect:
      Ok.label: "a"
    Given:
      item: {"Error": {"id": 9}}
    Expect:
      Error.id: 9
"""
        self.check(source, data=data)
        self.check("Uses: data\nExports: Result", data=data)
        for old, new, error in (
            ('"label": "a"', '"label": 0', "item.Ok.label.*expected text"),
            ('"id": 9', '"id": true', "item.Error.id.*expected integer"),
            ("Ok.label", "Ok.id", "unknown result field Ok.id"),
            ("Error.id", "Bad.id", "unknown result field Bad.id"),
        ):
            with self.subTest(value=new), self.assertRaisesRegex(ValueError, error):
                self.check(source.replace(old, new), data=data)

    def test_recursive_variant_with_nested_payloads(self):
        source = """Public Variant Tree[T]:
  Leaf: T
  Branch: List[Tree[T]]
Public Class Forest:
  Fields:
    root: Tree[integer] = {"Branch": [{"Leaf": 2}]}
Public Constant EMPTY: Tree[text] = {"Branch": []}
"""
        self.check(source)
        with self.assertRaisesRegex(ValueError, r"root default\.Branch\[0\].Leaf.*integer"):
            self.check(source.replace('"Leaf": 2', '"Leaf": "x"'))

    def test_variant_payloads_use_concrete_method_types(self):
        source = """Public Variant Lookup[T]:
  Found: T
  Missing: none
Public Class Cache[Value]:
  Methods:
    Pure find(key: text) -> Lookup[Value]
  Examples:
    Given:
      type: "Cache[integer]"
      calls: [["find", "x"]]
    Expect:
      results: [{"Found": 7}]
"""
        self.check(source)
        with self.assertRaisesRegex(ValueError, "find result.Found.*expected text"):
            self.check(source.replace("Cache[integer]", "Cache[text]"))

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
        self.check("""Public Constant SCALE: real = 2
Public Variable names: Map[integer, text] = {"1": "one"}
Public Variable state: Optional[Tuple[Random]]
Public Pure Function apply[T]:
  Inputs:
    stream: Iterator[T]
    f: Callable[T, TypeOf[any], T]
    extra: Optional[json] = null
  Returns: List[T]
  Behavior:
    Transform the values.
""")
        for source, error in (
            ("Public Constant MAX: integer = true", "MAX.*integer"),
            ('Public Variable names: Map[integer, text] = {"x": "y"}', "expected integer"),
            ('Public Variable names: Map[text, boolean] = {"x": 0}', "expected boolean"),
            ("Public Variable item: Pair[real, integer] = [3]", "two items"),
            ("Public Variable f: Callable", "return type"),
            ("Public Variable maybe: Optional[Invalid]", "Invalid"),
            ("Public Variable queue: Queue[integer]", "Queue"),
            ("Public Class Box[T]:\n  Fields:\n    value: T[integer]", "type parameter"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, error):
                self.check(source)

    def test_function_defaults_and_whole_results(self):
        source = """Public Function display:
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
