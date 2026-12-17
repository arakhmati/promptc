# promptc

Write a typed public API, English behavior and executable examples in a
`.prompt` file. The parser produces a target-independent JSON syntax tree.
The [project file](promptc.toml) selects Python, Rust, C++ or a combination.

Each prompt maps to **one implementation per target**. Generate it with a
local model or write it yourself. Commit accepted sources and their locks
to Git so anyone with the toolchain can build that revision offline.

## Run the same program three ways

Run these commands at the repository root with Python 3.12+, `rustc` supporting
edition 2024 and `g++` supporting C++23. Set `RUSTC` or `CXX` to override compiler
paths. For Python alone, omit the native commands and `--target all`.

```sh
python promptc.py check src/jobs.prompt
python promptc.py build src/jobs.prompt --target all
python build/python/jobs.py 2 "send email" 1 save 3 archive 2 print
build/rust/jobs 2 "send email" 1 save 3 archive 2 print
build/cpp/jobs 2 "send email" 1 save 3 archive 2 print
```

Each program prints `save`, `send email`, `print` and `archive` on separate lines.
Windows executables have the suffix `.exe`. This [scheduler](src/jobs.prompt)
excerpt shows how the example preserves the order of the two priority 2 jobs.

```text
Uses: stl

Struct Scheduler:
  pending: BinarySearchTree[integer, Queue[text]]

Pure Function schedule:
  Inputs:
    jobs: List[Pair[integer, text]]
  Returns: List[text]
  Behavior:
    Each pair gives a priority and a job name. Put the names in a fresh
    scheduler with one queue per priority. Visit lower numbers first.
    Within each priority, keep the order of arrival, including duplicates.
    Return just the names and leave the input unchanged.
  Examples:
    Given:
      jobs: [[2, "send email"], [1, "save"], [3, "archive"], [2, "print"]]
    Expect:
      result: ["save", "send email", "print", "archive"]
```

## Explore the examples

| Specification | AST | Python | Rust | C++ | Cases |
| --- | --- | --- | --- | --- | ---: |
| [Job scheduler](src/jobs.prompt) | [JSON](src/jobs.ast.json) | [jobs.py](generated/python/jobs.py) | [jobs.rs](generated/rust/jobs.rs) | [jobs.cpp](generated/cpp/jobs.cpp) | 3 |
| [Quine–McCluskey](src/quine_mccluskey.prompt) | [JSON](src/quine_mccluskey.ast.json) | [Python](generated/python/quine_mccluskey.py) | [Rust](generated/rust/quine_mccluskey.rs) | [C++](generated/cpp/quine_mccluskey.cpp) | 11 |
| [2048](src/2048.prompt) | [JSON](src/2048.ast.json) | [2048.py](generated/python/2048.py) | [2048.rs](generated/rust/2048.rs) | [2048.cpp](generated/cpp/2048.cpp) | 12 |
| [Entity-component system](src/ecs.prompt) | [JSON](src/ecs.ast.json) | [ecs.py](generated/python/ecs.py) | [ecs.rs](generated/rust/ecs.rs) | [ecs.hpp](generated/cpp/ecs.hpp) | 7 |
| [Relay](src/relay.prompt) | [JSON](src/relay.ast.json) | [relay.py](generated/python/relay.py) | [relay.rs](generated/rust/relay.rs) | [relay.cpp](generated/cpp/relay.cpp) | 12 |
| [Vector operations](src/vectors.prompt) | [JSON](src/vectors.ast.json) | [vectors.py](generated/python/vectors.py) | [vectors.rs](generated/rust/vectors.rs) | [vectors.hpp](generated/cpp/vectors.hpp) | 6 |
| [Squared distance](src/similarity.prompt) | [JSON](src/similarity.ast.json) | [Python](generated/python/similarity.py) | [Rust](generated/rust/similarity.rs) | [C++](generated/cpp/similarity.cpp) | 3 |
| [Standard library](stl/stl.prompt) and its five collections | [JSON](stl/stl.ast.json) | [stl.py](generated/python/stl.py) | [stl.rs](generated/rust/stl.rs) | [stl.hpp](generated/cpp/stl.hpp) | 10 |

Install the [mixed build prerequisites](#call-c-from-python) and run
**`python check_all.py`** to check the driver, AST exports, 39 snapshots for
13 prompts and all 64 examples per target. The suite compares Relay exports
byte for byte and runs six vector and three distance examples through the
Python/C++ binding, for 192 single-language runs and 9 mixed runs.

## Write a prompt

Indent by two spaces. Start a library with `Module: library`. Put optional
headers before declarations, as in [Relay](src/relay.prompt).

```text
Uses: ecs
Requires: files, browser

Struct Room:
  rows: Tuple[text]  # Equal-length rows from top to bottom.
  name: text = "Practice"  # Room title.
```

### Public names and dependencies

- `Struct` declares record fields. A field can have a JSON default. Add a
  read-only `Property` after the fields for a computed value such as
  [Solution.term_count](src/quine_mccluskey.prompt).
- `Class` declares optional `Fields`, then `Behavior`, `Methods` and optional
  `Examples`. The earlier spelling `Type` also works.
- `Function` declares named `Inputs`, a `Returns` type, `Behavior` and optional
  `Examples`. Inputs can have JSON defaults. A function, struct or class can
  take type parameters, as in `Function first[Element]`.
- `Constant LIMIT: integer = 3` declares a fixed value. `Variable title: text`
  declares writable module state. A variable may also have an initializer.
- `Uses` lists direct dependencies by module name, separated by commas.
  The driver looks for sibling prompts. For `stl` it also checks the project's
  [standard library](stl/stl.prompt) and then the bundled copy. Cycles fail.
- Refer to an imported type as `ecs.Entity` or use its short name when
  unambiguous. Local names take precedence. `Exports` makes selected imported
  types public again. The standard library uses it to expose five classes.

Implementations may add private helpers. Staged Python libraries restrict
ordinary module access to declarations and explicit re-exports. The driver
checks direct dependency references in all three languages and looks for
native library declarations. Aliases, dynamic access and complex native syntax
can evade these checks.

For example, this public interface lets a caller read a limit, change the
current count and call two declared methods. The implementation can choose
its own storage and additional private methods.

```text
Module: library

Constant LIMIT: integer = 5
Variable count: integer = 0

Class Counter:
  Fields:
    value: integer = 0
  Behavior:
    Start at zero and add each increment to the current value.
  Methods:
    add(amount: integer) -> none
    Pure read() -> integer
```

The [two-module test](test_public_api.py) exercises these declarations,
including attempts to use an undeclared cache, function and method.

### Types and the AST

| Type | Meaning |
| --- | --- |
| `integer`, `real`, `boolean`, `text` | Whole number, real number, truth value or string |
| `none`, `Optional[T]` | No return value, or a value of type `T` that may be absent |
| `List[T]`, `Tuple[T]`, `Iterator[T]` | List, homogeneous tuple or stream of elements |
| `Pair[K, V]`, `Map[K, V]` | Two values in order, or a mapping from keys to values |
| `Callable[A, B, R]`, `TypeOf[T]` | A function with result type last, or a type object |
| `any`, `json`, `Random` | Unconstrained value, JSON data or a supplied random generator |

```sh
python promptc.py ast src/jobs.prompt
python promptc.py ast src/quine_mccluskey.prompt --function minimize
python promptc.py type 'BinarySearchTree[integer, Queue[text]]'
```

The [scheduler AST](src/jobs.ast.json) records the field spelling and its
nested structure in `type_refs`.

```json
{
  "name": "BinarySearchTree",
  "arguments": [
    {"name": "integer", "arguments": []},
    {"name": "Queue", "arguments": [{"name": "text", "arguments": []}]}
  ]
}
```

`ast` parses the grammar. `check` resolves imports, checks names and generic
arity, then validates defaults, example arguments and expected values.
`type` shows conventional spellings such as `list[int]`, `Vec<i64>` and
`std::vector<std::int64_t>`. Implementations choose their internal storage
and ownership. Abstract type parameters stay unconstrained until specialized.

### Examples and purity

Use one-line JSON for example values. Supply inputs by name. For a single
struct argument, you can write its fields directly under `Given`. Check
`result` for the whole value or use paths like `board.cells` to select fields,
properties and dictionary keys. Tuples use JSON arrays. A `Random` example
can use `{"seed": 7}` or `{"choices": [1], "draws": [0.9]}`. Scripts give the
same choice indices and draws across languages whose seeded generators differ.

For a class, name the concrete type and call methods on one fresh instance.
Each call has a corresponding result, including `null` for a void method.

```text
  Examples:
    Given:
      type: "Queue[text]"
      calls: [["enqueue","Ada"], ["enqueue","Max"], ["dequeue"], ["front"], ["size"]]
    Expect:
      results: [null, null, "Ada", "Max", 1]
```

`Pure Function` promises deterministic results from its arguments. Pure code
and its helpers can change local scratch data. They must preserve arguments
and avoid mutable globals, user input and output, files, UI, network, clocks
and external randomness. A `Pure` method also preserves its receiver. In 2048,
`slide` is pure while `spawn` advances the caller's random generator.

The AST records `"pure": true` for every target. Python checks common effects
and directly named local helpers, and guards console streams during pure
examples. These diagnostics can miss violations or flag valid code. Passing
examples cannot prove purity.

## Use the standard library

Add `Uses: stl` to your prompt. Each collection has its own source and two
shared examples. All start empty, expose `size()` and return an `items()`
snapshot. Empty removals and missing lookups return an optional value.

| Class | Other methods |
| --- | --- |
| [LinkedList[Element]](stl/linked_list.prompt) | `push_front`, `pop_front`, `front` |
| [Stack[Element]](stl/stack.prompt) | `push`, `pop`, `top` |
| [Queue[Element]](stl/queue.prompt) | `enqueue`, `dequeue`, `front` |
| [Deque[Element]](stl/deque.prompt) | `push_front`, `push_back`, `pop_front`, `pop_back`, `front`, `back` |
| [BinarySearchTree[Key, Value]](stl/binary_search_tree.prompt) | `insert`, `get`, `remove` |

The stack lists the top first. The unbalanced tree requires totally ordered
keys, visits them in ascending order and replaces duplicate keys' values.
Sorted insertion can make lookup linear. Native reads may clone or copy
elements. Python returns references. The scheduler removes, updates and
reinserts each queue to keep behavior consistent.

## Configure targets

The nearest `promptc.toml` above the source defines the project root. Here
is a shortened version of [this project's settings](promptc.toml).

```toml
[build]
targets = ["python", "rust", "cpp"]
default = "python"

[targets.python]
version = "3.12"
capabilities = ["graphics", "keyboard", "files", "browser"]
graphics = "Tkinter"

[targets.rust]
edition = "2024"
guidance = "Prefer safe Rust, borrowing inputs and owning results."

[targets.cpp]
standard = "c++23"
```

`--target all` follows the configured list in order. An explicit `--target`
can select any supported backend even if omitted from that list. Python's
version is a minimum for the active interpreter. The driver passes the Rust
edition and C++ standard to the compilers. Target guidance goes into the
model request. None of these settings change the AST.

`Requires` names capabilities such as graphics or keyboard input. If a target
lists capabilities, it must include every requirement. Omitting the list
leaves capabilities unrestricted. Settings named after a requirement, such
as `graphics`, tell the model how to implement it. The driver does not install
libraries or probe the display.

### Try a language without a registered backend

```sh
python promptc.py build src/vectors.prompt --target zig --model MODEL
```

For unregistered targets, an explicit model or saved response produces an
unverified source draft in `build/drafts/zig/vectors.zig`. The driver leaves
the accepted snapshots alone. Compiling and testing that language requires
adding a backend.

### Call C++ from Python

The `accelerated` profile runs the same Python [distance program](src/similarity.prompt)
against a compiled C++ [vectors library](generated/cpp/vectors.hpp).

```toml
[profiles.accelerated]
target = "python"

[profiles.accelerated.bindings]
vectors = { target = "cpp", via = "pybind11" }
```

Install development headers for the active Python and the pinned pybind11
version. Ordinary single-language builds work without pybind11.

```sh
python -m pip install pybind11==3.1.0
python promptc.py test src/similarity.prompt --profile accelerated
python promptc.py build src/similarity.prompt --profile accelerated
python build/accelerated/similarity.py 1,2 4,6
```

The result is `25`. The driver checks the [generated wrapper](generated/accelerated/vectors.bind.cpp)
against public declarations and compiles a local extension. Python hosts can
bind direct C++ libraries with ordinary functions, constants and simple
structs. Values may use scalars, lists, tuples, pairs, maps and optionals.
The binding subset excludes classes, generics, defaults, properties, mutable
variables and re-exports. Container arguments and results cross the boundary
by value. Both list and homogeneous tuple results become Python lists.
Large arrays may need a different adapter to avoid copies. Linux has been tested. macOS has a build path but
remains untested. Windows extension builds are unavailable.

## Test and snapshot a compilation

| Command | Purpose |
| --- | --- |
| `verify` | Check the accepted source, settings, compiler, tests and dependency locks offline. |
| `build` | Verify, stage dependencies and assets, then compile native programs or check headers. |
| `test` | Exercise a working implementation without replacing its lock. |
| `accept-authored` | Test an existing implementation and write its lock. |
| `regenerate` | Ask a local Ollama model for code or replay a saved response. Test before replacing the source and lock. |

```sh
python promptc.py verify src/jobs.prompt --target all
python promptc.py test src/jobs.prompt --target rust
python promptc.py regenerate src/jobs.prompt --target rust --model MODEL
python promptc.py regenerate src/jobs.prompt --target cpp --fixture response.cpp
```

Replace `MODEL` with an installed model name or supply a raw source file for
one target. Generation includes the AST, direct dependency interfaces,
selected settings and relevant native test clients. Tests execute candidate
code under your account. Use trusted inputs and one writer at a time.

Python runs embedded examples directly. Optional `name.rules.py` or `rules.py`
scripts receive the staged path. Native examples need an adapter such as
[jobs.native.py](src/jobs.native.py) or the [shared collection runner](stl/collections.native.py).
It receives the executable path and language as arguments and the AST on
standard input. Libraries can supply `name_test.rs` and `name_test.cpp` clients.

### What to commit

- Keep prompts, tests, adapters, assets, configuration and driver in Git.
  Refresh review copies with `python promptc.py ast src/jobs.prompt > src/jobs.ast.json`.
- Commit each source in `generated/python`, `generated/rust` or `generated/cpp`
  with its [adjacent lock](generated/python/jobs.lock.json). Libraries use
  `.py`, `.rs` and `.hpp`. C++ programs use `.cpp`. Collection modules live
  under `_stl/` to avoid shadowing Python's `queue`.
- For mixed builds, also commit the [profile lock](generated/accelerated/similarity.lock.json)
  and wrapper. The host stays in `generated/python/`. Rebuild binaries and
  extensions in `build/`.

Locks pin the prompt and implementation bytes, effective target settings,
driver, tests, assets and direct dependency locks. Changing the default
target leaves other snapshots intact. A changed dependency requires checking
its consumers again. Review and accept dependencies first, then their users.

```sh
python promptc.py accept-authored src/ecs.prompt --target all
python promptc.py accept-authored src/relay.prompt --target all
python promptc.py verify src/relay.prompt --target all
```

Targets succeed independently. A failure on the last target leaves earlier
acceptances in place. Use `--profile` with `verify`, `test`, `build` or
`accept-authored`. Regenerate the individual sources by target.

Older prompts with a `Language` header still parse. Outside projects that
header selects the allowed targets and the driver keeps sources and locks
beside the prompt. Legacy descriptions bypass the new type checks. Review
and re-accept older snapshots to refresh their locks.

## Play the games

### Relay

```sh
python promptc.py build src/relay.prompt
python build/python/relay.py
```

The game writes `relay.html` and opens it in a browser. To save a standalone
offline copy, run `python build/python/relay.py --export relay.html`.
Native builds accept the same flag. Rust embeds the template. Keep
`relay.template.html` beside the C++ executable.

Move with arrows, WASD or swipes. Amber follows your controls. Blue mirrors
horizontal moves. Dock both couriers at once. Use walls to let one wait.
A green switch opens the gate for the next turn. Press **H** for an optimal
move, **Z** to undo and **R** to restart.

Both couriers plan against the same ECS snapshot before collisions resolve.
Reverse breadth-first search supplies hints. A reference model checks 3,469
reachable states and 13,876 transitions. The six room pars are 6, 7, 9, 8,
14 and 17 moves.

The engine adapts [arakhmati/ecs](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/ecs/ecs.py)
and its [movement test](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/unit_tests/test_ecs.py).
The [movement system](https://github.com/arakhmati/rogue/blob/154fb6d3905339cb35b76ef98efd4672a36f8fdd/rogue/systems/movement_system.py)
illustrates why component queries must include matching entities with extra
components.

### 2048

```sh
python promptc.py build src/2048.prompt
python build/python/2048.py
```

Play on a desktop with Tkinter. Move with arrows or WASD. Restart at any
time or continue after reaching 2048. Rust and C++ builds launch the
[shared Tk display](src/2048_ui.py) through Python. Each native engine owns
the board, score, random placement and moves. Use its `--play` mode to send
commands on standard input and receive JSON frames without a display.

## Minimize a Boolean function

```sh
python promptc.py build src/quine_mccluskey.prompt
python build/python/quine_mccluskey.py 3 --ones 1 3 7 --dc 5 --details
```

Allowing row 5 completes the odd rows. The answer is `C`, the least
significant bit. The exact search minimizes term count, then literal count,
then the sorted mask tuple. Each implementation is tested on 7,171 reference
cases. Search can grow exponentially. Native minterm numbers are unsigned
64-bit integers. See E. J. McCluskey Jr.,
[Minimization of Boolean Functions](https://fab.cba.mit.edu/classes/862.22/notes/computation/McCluskey-1956.pdf)
(1956) for the method and the first two criteria.
