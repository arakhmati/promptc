# promptc

Write a module's public interface in a `.prompt` file, describe the behavior
in English, and put executable examples next to each declaration. **promptc**
parses this into a JSON syntax tree. It can ask a local model for an
implementation in each selected language and check it before acceptance.
Private helpers and target-specific storage choices are welcome.

Keep one accepted source file per prompt per language in Git. Each has its own
lock. A checkout can build and run the chosen implementations offline.

## One program in three languages

The [job scheduler](examples/jobs/jobs.prompt) groups names by priority.
A binary search tree visits priorities in order. A queue at each key keeps
jobs with the same priority in arrival order.

```text
Language: Python, Rust, C++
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

Run these commands from the repository root with Python 3.10 or later.
For native builds and tests, install a Rust compiler supporting the 2021
edition and a C++17 compiler. The driver uses `rustc` and `g++` by default.
Set `RUSTC` or `CXX` to select a different compatible compiler executable.

```sh
python promptc.py test examples/jobs/jobs.prompt --target all
python promptc.py build examples/jobs/jobs.prompt --target all
python examples/jobs/build/python/jobs.py 2 "send email" 1 save 3 archive 2 print
examples/jobs/build/rust/jobs 2 "send email" 1 save 3 archive 2 print
examples/jobs/build/cpp/jobs 2 "send email" 1 save 3 archive 2 print
```

All three print `save`, `send email`, `print` and `archive`, one per line.
Use `--target python`, `--target rust` or `--target cpp` to select one.
Omitting the flag selects the first language declared in the prompt.
On Windows, compiled executables have the suffix `.exe`.

## Examples and standard library

Run **`python check_all.py`** to check every prompt under `examples/` and
`stl/`. It runs the driver tests, compares exported ASTs, verifies the locks,
executes the examples for all three targets and compares Relay's exported
pages byte for byte. Each of the 55 embedded cases runs three times.

| Specification | AST | Python | Rust | C++ | Examples |
| --- | --- | --- | --- | --- | ---: |
| [Collections](stl/stl.prompt) | [JSON](stl/stl.ast.json) | [stl.py](stl/stl.py) | [stl.rs](stl/stl.rs) | [stl.hpp](stl/stl.hpp) | 10 |
| [Job scheduler](examples/jobs/jobs.prompt) | [JSON](examples/jobs/jobs.ast.json) | [jobs.py](examples/jobs/jobs.py) | [jobs.rs](examples/jobs/jobs.rs) | [jobs.cpp](examples/jobs/jobs.cpp) | 3 |
| [Quine–McCluskey](examples/quine_mccluskey/quine_mccluskey.prompt) | [JSON](examples/quine_mccluskey/quine_mccluskey.ast.json) | [Python](examples/quine_mccluskey/quine_mccluskey.py) | [Rust](examples/quine_mccluskey/quine_mccluskey.rs) | [C++](examples/quine_mccluskey/quine_mccluskey.cpp) | 11 |
| [2048](examples/2048/2048.prompt) | [JSON](examples/2048/2048.ast.json) | [2048.py](examples/2048/2048.py) | [2048.rs](examples/2048/2048.rs) | [2048.cpp](examples/2048/2048.cpp) | 12 |
| [ECS](examples/relay/ecs.prompt) | [JSON](examples/relay/ecs.ast.json) | [ecs.py](examples/relay/ecs.py) | [ecs.rs](examples/relay/ecs.rs) | [ecs.hpp](examples/relay/ecs.hpp) | 7 |
| [Relay](examples/relay/relay.prompt) | [JSON](examples/relay/relay.ast.json) | [relay.py](examples/relay/relay.py) | [relay.rs](examples/relay/relay.rs) | [relay.cpp](examples/relay/relay.cpp) | 12 |

To play 2048, run `python examples/2048/2048.py` on a desktop with Tkinter.
Building the prompt for Rust or C++ produces a native game engine. Launching
either executable opens [the shared Tk window](examples/2048/2048_ui.py)
using Python. Moves, scoring, random tile placement and game state all live
in the selected engine. The native `--play` mode accepts commands on standard
input and emits JSON frames without a display. Use scripted random choices
in portable examples since seeded generators differ by language.

## Typed collections

Add `Uses: stl` to import the [standard library](stl/stl.prompt). Use square
brackets for type arguments, including nested ones. These declarations
are also valid with user-defined types such as `Queue[Job]`.

| Declaration | Example | Operations |
| --- | --- | --- |
| `LinkedList[Element]` | `LinkedList[text]` | `push_front`, `pop_front`, `front` |
| `Queue[Element]` | `Queue[Job]` | `enqueue`, `dequeue`, `front` |
| `Stack[Element]` | `Stack[integer]` | `push`, `pop`, `top` |
| `Deque[Element]` | `Deque[Position]` | `push_front`, `push_back`, `pop_front`, `pop_back`, `front`, `back` |
| `BinarySearchTree[Key, Value]` | `BinarySearchTree[text, Queue[integer]]` | `insert`, `get`, `remove` |

All five start empty and support `size()` and `items()`. The tree requires
totally ordered keys. Inserting a duplicate key updates its value. The tree
is unbalanced, so sorted insertion can make lookup linear. Missing lookups
and empty pops return an optional value. Reading the native collections can
require copyable or cloneable elements. Python returns references to stored
objects. Use immutable elements or remove, update and reinsert an element
as the scheduler does.

The following is an excerpt from the queue declaration.

```text
Type Queue[Element]:
  Behavior:
    Start empty. Enqueue at the back. Dequeue from the front, oldest first.
  Methods:
    enqueue(value: Element) -> none
    dequeue() -> Optional[Element]
    Pure front() -> Optional[Element]
    Pure size() -> integer
    Pure items() -> List[Element]
  Examples:
    Given:
      type: "Queue[text]"
      calls: [["enqueue","Ada"], ["enqueue","Max"], ["dequeue"], ["front"], ["size"]]
    Expect:
      results: [null, null, "Ada", "Max", 1]
```

Each call starts with a method name. The results list gives one expected
return per call, including `null` for methods that return nothing. A pure
method leaves the receiver and arguments unchanged. Type parameters also
work on `Struct Entry[Key, Value]` and `Function first[Element]`.

```sh
python promptc.py type 'BinarySearchTree[integer, Queue[text]]'
python promptc.py ast examples/jobs/jobs.prompt
```

| Prompt | Python | Rust | C++ |
| --- | --- | --- | --- |
| `integer` | `int` | `i64` | `std::int64_t` |
| `text` | `str` | `String` | `std::string` |
| `boolean` | `bool` | `bool` | `bool` |
| `List[T]` | `list[T]` | `Vec<T>` | `std::vector<T>` |
| `Pair[K, V]` | `tuple[K, V]` | `(K, V)` | `std::pair<K, V>` |
| `Optional[T]` | `Optional[T]` | `Option<T>` | `std::optional<T>` |
| `Queue[text]` | `stl.Queue[str]` | `stl::Queue<String>` | `promptc::Queue<std::string>` |

The `type` command shows conventional spellings. Native collection sizes use
`usize` and `std::size_t`. The AST retains the original words and provides
nested `type_refs` for explicit generic annotations. For example, the
scheduler's `pending` field has this type tree.

```json
{
  "name": "BinarySearchTree",
  "arguments": [
    {"name": "integer", "arguments": []},
    {"name": "Queue", "arguments": [{"name": "text", "arguments": []}]}
  ]
}
```

The parser checks argument counts for known generic types. English field
descriptions remain valid, and type inference and ownership choices are
left to the implementation.

## Relay and the entity-component system

[Relay](examples/relay/relay.prompt) is a six-room puzzle built on a reusable
[entity-component system](examples/relay/ecs.prompt). Start the game from the
repository root with Python 3.10 or later.

```sh
python promptc.py verify examples/relay/relay.prompt --target all
python examples/relay/relay.py
```

The second command writes `relay.html` in the current directory and opens it.
Use `python examples/relay/relay.py --export relay.html` to save a standalone
copy for a phone or another machine. It plays offline. Native Relay binaries
support the same export flag. Rust embeds the page template at compile time.
Keep the staged `relay.template.html` beside the C++ binary when moving it.

Move with the arrows, WASD or swipes. Amber follows the controls. Blue mirrors
horizontal moves. Dock both at once. A wall lets one courier wait while the
other moves. A courier on a green switch opens the gate for the next turn.
Use **H** to see one optimal move, **Z** to undo and **R** to restart.

### From one prompt to two

An optional `Uses` line after the language names sibling modules. For example,
the game starts with

```text
Language: Python, Rust, C++
Uses: ecs

Struct Room:
  rows: tuple of equal-length text rows, top to bottom
  name: room title, default Practice
```

This puts `"uses": ["ecs"]` in the [game AST](examples/relay/relay.ast.json).
Each source still produces one module. The engine owns snapshots, component
queries and scheduling. The game supplies Position, Drive and Intent components.
The two steering systems plan against the same world. A later system resolves
collisions, so neither courier gets to move first.

Each implementation explores every reachable position using that same turn
function. Reverse breadth-first search supplies par and a shortest hint even
for positions reached after a mistake. The offline page walks the resulting
table. Undo restores an earlier index. This works well for two couriers on a
small board. More independent actors would increase the table size quickly.

### Testing and pinning modules

```sh
python promptc.py test examples/relay/ecs.prompt
python promptc.py test examples/relay/relay.prompt
python promptc.py ast examples/relay/relay.prompt --function step
```

The ECS suite exercises branching histories, projection, simultaneous planning
and the ten-entity simulation. An independent reference model checks all
3,469 reachable pairs, their 13,876 directional transitions and shortest
hints. The six rooms take 6, 7, 9, 8, 14 and 17 moves at par.

List multiple modules with commas. Resolve each name to a sibling
`<name>.prompt`. If there is no sibling `stl.prompt`, `Uses: stl` selects
the bundled library. Implementation commands verify dependencies recursively
for the selected target.
The driver rejects cycles and stages verified modules alongside a candidate.
Generation provides the model with the dependency ASTs. Each module's
lock pins the hashes of its direct dependencies' lock files. Changing a
dependency invalidates downstream snapshots, even after the dependency
itself has been accepted again.

After editing the engine and its implementation, review and accept the
engine first, then recheck the game against the new engine.

```sh
python promptc.py accept-authored examples/relay/ecs.prompt --target all
python promptc.py accept-authored examples/relay/relay.prompt --target all
python promptc.py verify examples/relay/relay.prompt --target all
```

The engine adapts [arakhmati/ecs](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/ecs/ecs.py)
and its [movement test](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/unit_tests/test_ecs.py).
The [movement system](https://github.com/arakhmati/rogue/blob/154fb6d3905339cb35b76ef98efd4672a36f8fdd/rogue/systems/movement_system.py)
illustrates why a position and velocity query must include actors with
other components too. The new version explicitly orders priorities, preserves
registration order and collects all actions in a group before applying them.
It uses a shallow copy of the entity index per edit and shares unchanged
read-only rows. Components are immutable values supplied by the game.

## Write a specification

The scheduler above shows the basic declaration form. A function can have
several examples. An expectation can select just the fields it cares about.
To see a function with partial expectations, run

```sh
python promptc.py ast examples/quine_mccluskey/quine_mccluskey.prompt --function minimize
```

For example, the first element of `functions.minimize.examples` is

```json
{
  "given": {"width": 3, "ones": [1, 3, 7], "dont_cares": [5]},
  "expect": {"expression": "C"}
}
```

### Pure functions

Use `Pure Function` when the same argument values always give the same
result. The function can read its explicit arguments, create new values and
modify local scratch space. It leaves its inputs alone. It must avoid mutable
global state, user input, console output, files, UI, network, clocks and
external randomness. Helpers share that responsibility.

For example, 2048's `slide` computes a new board. Its `spawn` function advances
the caller's random generator, so only the former carries the marker.
Relay's `replay` accepts a command string. The user interface reads keystrokes
and passes their values into the game.

The parser adds `"pure": true` to marked function nodes. An ordinary `Function`
makes no promise and its AST stays unchanged. The generator receives the
marker and its meaning, including in dependency specifications. The source
hash changes when you add or remove the marker.

Python checks catch common violations such as direct global writes, changes
to argument fields or collections, standard streams and calls to input, print
or open. They follow directly named helpers in the same module. The example
runner also guards the three Python console streams during a marked call.
These checks are diagnostic. Aliases, dynamic dispatch, other modules and
unexercised paths can escape detection, and some local names can trigger
false positives. Rust and C++ use the same specification and examples.
The diagnostic pass only analyzes Python. A passing build does not prove purity.

### Reading the grammar

- Use two spaces per level. Start with `Language`, optionally add
  `Module: library`, then list dependencies with `Uses` if needed. Declare
  types, structs and functions. Write behavior in plain English.
- `Examples` is optional. Each example has a `Given` and an `Expect`. Values use
  one-line JSON, including quoted strings, arrays, objects, booleans and null.
  Expectations compare data directly. There is no expression evaluation.
- Supply input arguments by name. For a single struct input, write its fields
  directly or nest them under the argument name. The Python runner builds nested
  records from JSON objects and leaves omitted fields to constructor defaults.
  Inputs described as tuples or immutable grids use tuples for their arrays.
- Use `result` for a whole return value, or check selected attributes, properties
  or dictionary keys with paths such as `board.cells`. Tuples compare as arrays.
  A successful example says nothing about unspecified fields or untested inputs.
- A `random generator` accepts `{"seed": 7}` or a script such as
  `{"choices": [1], "draws": [0.9]}`. Each choice is a zero-based index into the
  sequence given to `choice`. Each draw is a value returned by `random`.
  The runner checks that all scripted calls are consumed exactly.

## Workflow

| Command | Behavior |
| --- | --- |
| `ast` | Parse a prompt and print JSON. Add `--function NAME` to focus on a single declaration. |
| `type` | Print the spelling of a type expression for one or all targets. |
| `verify` | Check the pinned hashes for the selected target and its dependencies offline. Check Python declarations without importing the program. |
| `build` | Verify, then stage the module and dependencies in a local `build/python`, `build/rust` or `build/cpp` directory. Compile native code or syntax-check a C++ header. |
| `test` | Exercise the working implementation before acceptance. Dependencies must have current locks. |
| `regenerate` | Request a candidate from a local model or replay a saved response. Check it before replacing the implementation and lock. |
| `accept-authored` | Run the same checks on an existing source file and record an authored snapshot. |

The prompt path is optional when the current directory contains a single
prompt. For commands that operate on implementations, `--target all` processes
each declared language independently in order. An earlier successful target
stays accepted if a later one fails. Replay a fixture for one target at a time.

### How examples run

Python runs function and method examples directly. An optional
`<stem>.rules.py` or `rules.py` receives the staged module's path as its
first argument. The Python example runner can construct nested records and
read selected return fields.

For native targets the driver compiles each program before testing it.
A library can supply `<stem>_test.rs` and `<stem>_test.cpp` as clients.
The `<stem>.native.py` adapter receives the executable path and language as
arguments and the selected AST on standard input. The adapter invokes the
binary or builds a typed client for each sequence of calls. See the
[scheduler adapter](examples/jobs/jobs.native.py) for a short example.
New native prompts with embedded examples need an adapter. Acceptance fails
if it is missing. Native interface coverage depends on the client and tests.

### Regenerate explicitly

Start Ollama locally and replace MODEL with an installed model name, or supply
a saved raw source response. All included snapshots were authored by Codex
and accepted offline.

```sh
python promptc.py regenerate examples/jobs/jobs.prompt --target rust --model MODEL
python promptc.py regenerate examples/jobs/jobs.prompt --target cpp --fixture response.cpp
```

Generation sends the parsed tree, dependency declarations and applicable
native test interfaces to the local model. Candidate tests compile and execute
code under your account. They provide no security sandbox. Use trusted
inputs and one writer at a time.

### Keep an accepted compilation in Git

Commit the prompt with its accepted source and lock for each language.
Also commit the driver, test adapters, reference tests, clients and assets.
Their hashes and the selected dependency locks make the snapshot verifiable.

| Target | Program | Library | Lock |
| --- | --- | --- | --- |
| Python | `name.py` | `name.py` | `name.lock.json` |
| Rust | `name.rs` | `name.rs` | `name.rs.lock.json` |
| C++ | `name.cpp` | `name.hpp` | `name.cpp.lock.json` or `name.hpp.lock.json` |

The model may produce different code on a future generation. Checking out
the Git revision restores the chosen bytes. If replacement is interrupted,
`verify` detects a mismatch. Updating one implementation affects that target.
Changing a shared prompt or the driver invalidates every affected target.

The adjacent `.ast.json` files are exports for review. Refresh one after
editing a prompt in a UTF-8 shell.

```sh
python promptc.py ast examples/jobs/jobs.prompt > examples/jobs/jobs.ast.json
```

## Boolean minimization

```sh
python examples/quine_mccluskey/quine_mccluskey.py 3 --ones 1 3 7 --dc 5 --details
```

Allowing row 5 fills the missing odd row. The answer is `C`, the least
significant bit. Each implementation is tested against 7,171 independent
minimization cases. The Rust and C++ inputs use unsigned 64-bit minterm numbers.

The solver orders covers by term count, total literals and then the sorted mask
tuple. It finds useful primes by tabulation and uses a memoized exact search
for the residual chart. The search may grow exponentially on large functions.
See E. J. McCluskey Jr., [Minimization of Boolean Functions](https://fab.cba.mit.edu/classes/862.22/notes/computation/McCluskey-1956.pdf)
(1956) for the algorithm and the first two criteria.
