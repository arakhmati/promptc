# promptc

Maintain a program as a `.prompt` file with a typed public API, English
behavior and executable examples. The parser turns it into a JSON abstract
syntax tree (AST). Write implementations by hand or ask a local model for
source, then save specific implementations in Git alongside the prompt.

A **project** groups related modules. An **instance** is one implementation
of a project in a language or a mix of languages. The
[similarity project](generated/similarity) has four instances. Three use a
single language. The fourth runs a Python program against a C++ library
through [configurable bindings](bindings/vectors.prompt). For a larger example,
see [one program in five languages](#one-program-in-five-languages), which
uses Python, C++, C, x86-64 assembly and CUDA together.

## Inspect the source

From the repository root, use Python 3.12 or newer. These commands work
offline without native compilers or a model.

```sh
python promptc.py ast src/lookup.prompt
python promptc.py check src/jobs.prompt
python promptc.py check bindings/vectors.prompt
python promptc.py verify src/similarity.prompt --instance accelerated
python check_all.py --source-only
```

The last command checks the saved ASTs and source snapshots. A source
snapshot records the exact files under review. Use `test` to exercise an
implementation and `accept-authored` to record a tested revision.

## Explore the examples

| Specification | AST | Python | Rust | C++ interface | C++ implementation | Cases |
| --- | --- | --- | --- | --- | --- | ---: |
| [Job scheduler](src/jobs.prompt) | [JSON](src/jobs.ast.json) | [jobs.py](generated/jobs/python/jobs.py) | [jobs.rs](generated/jobs/rust/jobs.rs) | [jobs.hpp](generated/jobs/cpp/jobs.hpp) | [jobs.cpp](generated/jobs/cpp/jobs.cpp) | 3 |
| [Lookup](src/lookup.prompt) | [JSON](src/lookup.ast.json) | [lookup.py](generated/lookup/python/lookup.py) | [lookup.rs](generated/lookup/rust/lookup.rs) | [lookup.hpp](generated/lookup/cpp/lookup.hpp) | [lookup.cpp](generated/lookup/cpp/lookup.cpp) | 3 |
| [Quine–McCluskey](src/quine_mccluskey.prompt) | [JSON](src/quine_mccluskey.ast.json) | [quine_mccluskey.py](generated/quine_mccluskey/python/quine_mccluskey.py) | [quine_mccluskey.rs](generated/quine_mccluskey/rust/quine_mccluskey.rs) | [quine_mccluskey.hpp](generated/quine_mccluskey/cpp/quine_mccluskey.hpp) | [quine_mccluskey.cpp](generated/quine_mccluskey/cpp/quine_mccluskey.cpp) | 11 |
| [2048](src/2048.prompt) | [JSON](src/2048.ast.json) | [2048.py](generated/2048/python/2048.py) | [2048.rs](generated/2048/rust/2048.rs) | [2048.hpp](generated/2048/cpp/2048.hpp) | [2048.cpp](generated/2048/cpp/2048.cpp) | 12 |
| [Entity-component system](src/ecs.prompt) | [JSON](src/ecs.ast.json) | [ecs.py](generated/relay/python/ecs.py) | [ecs.rs](generated/relay/rust/ecs.rs) | [ecs.hpp](generated/relay/cpp/ecs.hpp) | [ecs.cpp](generated/relay/cpp/ecs.cpp) | 7 |
| [Relay](src/relay.prompt) | [JSON](src/relay.ast.json) | [relay.py](generated/relay/python/relay.py) | [relay.rs](generated/relay/rust/relay.rs) | [relay.hpp](generated/relay/cpp/relay.hpp) | [relay.cpp](generated/relay/cpp/relay.cpp) | 12 |
| [Vector operations](src/vectors.prompt) | [JSON](src/vectors.ast.json) | [vectors.py](generated/similarity/python/vectors.py) | [vectors.rs](generated/similarity/rust/vectors.rs) | [vectors.hpp](generated/similarity/cpp/vectors.hpp) | [vectors.cpp](generated/similarity/cpp/vectors.cpp) | 6 |
| [Squared distance](src/similarity.prompt) | [JSON](src/similarity.ast.json) | [similarity.py](generated/similarity/python/similarity.py) | [similarity.rs](generated/similarity/rust/similarity.rs) | [similarity.hpp](generated/similarity/cpp/similarity.hpp) | [similarity.cpp](generated/similarity/cpp/similarity.cpp) | 3 |
| [Signal metrics](src/signal_ops.prompt) | [JSON](src/signal_ops.ast.json) | [signal_ops.py](generated/signal_report/python/signal_ops.py) | [signal_ops.rs](generated/signal_report/rust/signal_ops.rs) | [signal_ops.hpp](generated/signal_report/cpp/signal_ops.hpp) | [signal_ops.cpp](generated/signal_report/cpp/signal_ops.cpp) | 4 |
| [Signal report](src/signal_report.prompt) | [JSON](src/signal_report.ast.json) | [signal_report.py](generated/signal_report/python/signal_report.py) | [signal_report.rs](generated/signal_report/rust/signal_report.rs) | [signal_report.hpp](generated/signal_report/cpp/signal_report.hpp) | [signal_report.cpp](generated/signal_report/cpp/signal_report.cpp) | 3 |
| [Standard library and five collections](stl/stl.prompt) | [JSON](stl/stl.ast.json) | [stl.py](generated/stl/python/stl.py) | [stl.rs](generated/stl/rust/stl.rs) | [stl.hpp](generated/stl/cpp/stl.hpp) | Header only | 10 |

The 16 module prompts contain 74 examples per language. The
[accelerated instance](generated/similarity/accelerated) uses the same six
vector examples and three distance examples. The separate
[binding prompt](bindings/vectors.prompt) describes the Python interface to
the C++ library.

## One program in five languages

The [hybrid signal report](generated/signal_report/hybrid) analyzes one channel
of signed 16-bit PCM samples. For a nonempty input, every language contributes
to the same result. Python makes one call across the binding.

```python
metrics = signal_ops.analyze(samples=[-3, 1, 1, -2])
```

| Language | What runs | Result for this input |
| --- | --- | --- |
| [Python](generated/signal_report/hybrid/signal_report.py) | Read the samples and format the report | `min=-3 max=1 variation=7 energy=15` |
| [C++](generated/signal_report/hybrid/signal_ops.cpp) | Coordinate the native calls and return a [Metrics](generated/signal_report/hybrid/signal_ops.hpp) object through [pybind11](generated/signal_report/hybrid/signal_ops.bind.cpp) | Four signed 64-bit fields |
| [C](generated/signal_report/hybrid/extrema.c) | Find the smallest and largest sample | `-3` and `1` |
| [x86-64 assembly](generated/signal_report/hybrid/variation.S) | Sum the absolute changes between neighbors | `4 + 0 + 3 = 7` |
| [CUDA](generated/signal_report/hybrid/energy.cu) | Reduce the squared samples on the GPU | `9 + 1 + 1 + 4 = 15` |

The [report prompt](src/signal_report.prompt) uses the
[signal library](src/signal_ops.prompt). The [binding prompt](bindings/signal_ops.prompt)
exports only `Metrics` and `analyze` and releases the Python GIL during the
native call. The [instance TOML](generated/signal_report/hybrid/instance.toml)
assigns the private parts of the library to each language.

```toml
[native.signal_ops]
platform = "linux-x86_64"
headers = ["signal_kernels.h"]
c = ["extrema.c"]
assembly = ["variation.S"]
cuda = ["energy.cu"]
cuda_arch = "native"
```

The [private C ABI](generated/signal_report/hybrid/signal_kernels.h) passes a
pointer and length to each routine. The CPU and GPU use 64-bit integers
throughout. The CUDA kernel sums within warps and then blocks, with one
atomic addition per block. The empty case returns four zeros without
allocating device memory. Nonempty inputs require CUDA, and GPU errors
are reported to Python. For tiny inputs, the transfer and launch overhead
will dominate. This example demonstrates interoperability.

### Inspect the instance without a GPU

```sh
python promptc.py check bindings/signal_ops.prompt --instance hybrid
python promptc.py verify src/signal_report.prompt --instance hybrid
python promptc.py test src/signal_ops.prompt --instance python
python generated/signal_report/python/signal_report.py -3 1 1 -2
```

The last two commands use the separate Python reference implementation.
The [library lock](generated/signal_report/hybrid/signal_ops.lock.json) pins every
private source and header. The [host lock](generated/signal_report/hybrid/signal_report.lock.json)
pins that lock, the Python file, the binding prompt and the generated wrapper.

### Run all five languages together

Choose an x86-64 Linux machine with Python 3.12+ and its development headers,
pybind11, a C11 compiler, a C++20 compiler, the CUDA toolkit and a compatible
NVIDIA GPU. The assembly follows the System V AMD64 calling convention.
Override the tools with `CC`, `CXX` and `NVCC` as needed.

```sh
python -m pip install pybind11==3.1.0
python promptc.py build src/signal_report.prompt --instance hybrid
python build/signal_report/hybrid/signal_report.py -3 1 1 -2
```

Expected output

```text
min=-3 max=1 variation=7 energy=15
```

Run `python promptc.py test src/signal_report.prompt --instance hybrid` to test
the binding and host together. With the other toolchains installed,
`python check_all.py --with-cuda` also compares the extension with a Python
calculation at warp and block boundaries and beyond one full grid.
The default suite verifies the GPU sources offline and runs the portable
implementations.

## Write a prompt

Indent sections by two spaces. Give each public declaration a name and
specify its types. Describe the behavior in ordinary English. For example,
the [scheduler](src/jobs.prompt) uses a queue for each priority to preserve
the order of the two priority 2 jobs.

```text
Uses: stl

Class Scheduler:
  Fields:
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

### Classes and public names

A `Class` can have just `Fields`, like `Scheduler`. Add `Behavior`, `Methods`
and `Examples` as needed, in that order. For example, this library publishes
a constant, a variable and a class with two methods.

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

- A field or function input can have a JSON default. Put a read-only
  `Property` after the fields in `Fields` to declare a computed value, as in
  [Solution.term_count](src/quine_mccluskey.prompt).
- A `Function` declares named `Inputs`, a `Returns` type, `Behavior` and optional
  `Examples`. Classes, functions and variants accept type parameters in
  square brackets.
- `Constant` requires an initial value. `Variable` declares writable module
  state and can include an initial value.
- Start a library with `Module: library`. Follow with any `Uses`, `Requires`
  and `Exports` headers before the declarations. A program can start with
  the headers or its first declaration.
- `Uses` lists direct dependencies by module name, separated by commas.
  The driver looks for sibling prompts. For `stl` it also checks the project's
  [standard library](stl/stl.prompt) and then the bundled copy. Cycles fail.
- Refer to an imported type as `ecs.Entity` or use its short name when
  unambiguous. Local names take precedence. `Exports` makes selected imported
  types public again. The standard library uses it to expose five classes.

Implementations may add private helpers. Callers can use only the declared
API and explicit re-exports. Staged Python libraries restrict ordinary
module access, and the driver checks direct dependency references in all
three languages. The [public API tests](test_public_api.py) cover attempts
to access undeclared functions, methods and data. Dynamic access and
complex native syntax can evade these checks.

### Variants

A `Variant` identifies which of several named cases a value represents.
In the [lookup example](src/lookup.prompt), reading a zero is distinct
from reading past the end of a list.

```text
Variant Lookup[Value]:
  Found: Value
  Missing: none

Pure Function lookup:
  Inputs:
    values: List[integer]
    index: integer
  Returns: Lookup[integer]
  Behavior:
    Count positions from zero. Return Found with the value at that position.
    Return Missing for any negative index or any index past the last value.
  Examples:
    Given:
      values: [8, 0, 5]
      index: 1
    Expect:
      result: {"Found": 0}

    Given:
      values: [8, 0, 5]
      index: -1
    Expect:
      result: {"Missing": null}
```

A variant in JSON has exactly one case name as its key. A case of type `none`
takes `null`. The [lookup AST](src/lookup.ast.json) stores the declarations
under `variants`.

```json
{
  "Lookup": {
    "parameters": ["Value"],
    "cases": {"Found": "Value", "Missing": "none"}
  }
}
```

The Python implementation uses a union of typed dictionaries. Rust uses
an enum. C++ uses `std::variant` with `std::monostate` for the empty case.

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
class argument, you can write its fields directly under `Given`. Check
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

## Projects and instances

The nearest [promptc.toml](promptc.toml) above a source file names the
projects and lists their modules. Each module belongs to one project.
The distance program shares a project with its vector library.

```toml
[workspace]
default = "python"

[projects.similarity]
modules = ["vectors", "similarity"]
```

Every `generated/<project>/<instance>/` directory has its own
`instance.toml`, sources and locks. The instance name identifies a set of
choices. The `target` in its configuration selects the host language.

| Similarity instance | Settings | Source files |
| --- | --- | --- |
| Python | [instance.toml](generated/similarity/python/instance.toml) | [similarity.py](generated/similarity/python/similarity.py), [vectors.py](generated/similarity/python/vectors.py) |
| Rust | [instance.toml](generated/similarity/rust/instance.toml) | [similarity.rs](generated/similarity/rust/similarity.rs), [vectors.rs](generated/similarity/rust/vectors.rs) |
| C++ | [instance.toml](generated/similarity/cpp/instance.toml) | [similarity.hpp](generated/similarity/cpp/similarity.hpp), [similarity.cpp](generated/similarity/cpp/similarity.cpp), [vectors.hpp](generated/similarity/cpp/vectors.hpp), [vectors.cpp](generated/similarity/cpp/vectors.cpp) |
| Accelerated | [instance.toml](generated/similarity/accelerated/instance.toml) | [similarity.py](generated/similarity/accelerated/similarity.py), [vectors.hpp](generated/similarity/accelerated/vectors.hpp), [vectors.cpp](generated/similarity/accelerated/vectors.cpp), [vectors.bind.cpp](generated/similarity/accelerated/vectors.bind.cpp) |

The driver discovers instances by their `instance.toml` files. Use
`--instance accelerated` to select one by name. In this workspace
`--instance all` includes mixed instances and `--target all` selects the
single-language instances. Omitting both selects the workspace default.

In Python and Rust, a module prompt maps to a single file per instance.
In C++, the same prompt maps to a public `.hpp` and an implementation
`.cpp` under one lock.
The [C++ collections](generated/stl/cpp/instance.toml) set
`layout = "header-only"` so their template definitions are available to
callers. Collection modules live under `_stl/` to avoid shadowing Python's
`queue` module. Local build outputs go to `build/<project>/<instance>/`.

Python's version is a minimum for the active interpreter. The driver passes
the Rust edition and C++ standard to their compilers. Target guidance goes
into the model request. `Requires` names capabilities such as graphics or
keyboard input. If an instance lists capabilities, they must cover every
requirement. Settings named after a requirement tell the model how to
implement it, as in the [2048 Python instance](generated/2048/python/instance.toml).

## Configure Python bindings

The [accelerated instance](generated/similarity/accelerated/instance.toml)
selects a Python host and identifies the C++ dependency, binding backend
and binding prompt. The prompt path is relative to the workspace root.

```toml
[instance]
target = "python"

[targets.python]
version = "3.12"
guidance = "Use dataclasses, type annotations and the standard library."

[targets.cpp]
standard = "c++23"
layout = "split"
guidance = "Prefer RAII, value semantics and standard library containers."

[bindings.vectors]
target = "cpp"
via = "pybind11"
prompt = "bindings/vectors.prompt"
```

The [binding prompt](bindings/vectors.prompt) specifies what Python callers
see and how calls cross the language boundary. The
[binding AST](bindings/vectors.ast.json) records those choices separately
from the [vector API](src/vectors.ast.json).

```text
Binding vectors:
  Description: Add integer vectors or compute their dot product.
  Functions:
    dot
    add
  Arguments: named
  Release GIL: dot, add
```

- List the source names under `Functions`, `Classes` or `Constants`. Omitted
  declarations stay hidden. Every selection must be public in the
  [library prompt](src/vectors.prompt). A function entry such as
  `dot as product` exposes the function as `vectors.product` in Python.
  Update calls to `vectors.dot` in the Python host if you rename it.
- `Arguments: named` is the default. It allows positional and keyword calls.
  `Arguments: positional` allows only positional function arguments.
- `Release GIL` lists source function names, even for renamed functions.
  The wrapper releases Python's global interpreter lock during these
  native calls. Omit the line to keep the lock.
- `Description` supplies the Python module's docstring.

```sh
python promptc.py ast bindings/vectors.prompt
python promptc.py check bindings/vectors.prompt
```

The pybind11 backend handles ordinary functions, constants and simple
classes with public fields. Supported values include scalars, lists,
homogeneous tuples, pairs, maps and optionals. Containers cross the boundary
by value, and both list and homogeneous tuple results become Python lists.
Large arrays may require a different adapter to avoid copies. The backend
does not bind variants, generic declarations, methods, properties, defaults,
mutable variables or re-exports.

## Save a source snapshot

To record a revision without invoking a model, running examples or
compiling, edit the implementation and use `snapshot`. Update dependencies
before their callers. In the accelerated instance, snapshot the vectors
library first and the Python host second.

```sh
python promptc.py snapshot src/vectors.prompt --instance accelerated
python promptc.py snapshot src/similarity.prompt --instance accelerated
python promptc.py verify src/similarity.prompt --instance accelerated
```

The second command renders [vectors.bind.cpp](generated/similarity/accelerated/vectors.bind.cpp)
from the binding prompt and the public library API, then updates the
[host lock](generated/similarity/accelerated/similarity.lock.json).
A change to the C++ header or implementation affects the
[library lock](generated/similarity/accelerated/vectors.lock.json) and
therefore the host. Editing only the binding prompt requires refreshing
the host snapshot.

Commit the prompts, adapters, tests, assets, driver, workspace index and
instance settings. Include each implementation, wrapper and adjacent lock
in Git. Refresh the AST review copies whenever a prompt changes.

```sh
python promptc.py ast src/jobs.prompt > src/jobs.ast.json
python promptc.py ast bindings/vectors.prompt > bindings/vectors.ast.json
python check_all.py --source-only
```

Locks pin the prompt, instance settings, source files, driver, tests, assets
and direct dependency locks. Verification detects drift even when the
source files still have the same names. Each instance updates independently.
A failure on one leaves earlier snapshots in place.

## Test, build and regenerate

| Command | Purpose |
| --- | --- |
| `verify` | Check source, interface and lock contents offline. |
| `snapshot` | Check existing source and update its lock without compiling or running tests. |
| `test` | Exercise the implementation without replacing its lock. |
| `accept-authored` | Test an existing implementation and write its lock. |
| `build` | Verify, stage dependencies and assets, and build the selected instance. |
| `regenerate` | Ask a local Ollama model for source or replay a saved response. Test the candidate before replacing the source and lock. |

For all three languages, use Python 3.12+, a Rust compiler supporting
edition 2024 and a C++ compiler supporting C++23. Set `RUSTC` or `CXX` to
override compiler paths. For Python alone, use `--instance python` and omit
the native commands.

```sh
python promptc.py build src/jobs.prompt --target all
python build/jobs/python/jobs.py 2 "send email" 1 save 3 archive 2 print
build/jobs/rust/jobs 2 "send email" 1 save 3 archive 2 print
build/jobs/cpp/jobs 2 "send email" 1 save 3 archive 2 print
```

The expected output is `save`, `send email`, `print` and `archive` on
separate lines. Windows executables have the suffix `.exe`.

### Run the mixed instance

For Python/C++ builds on Linux or macOS, install the active interpreter's
development headers and pybind11. The extension build path does not cover
Windows. Single-language builds work without pybind11.

```sh
python -m pip install pybind11==3.1.0
python promptc.py test src/similarity.prompt --instance accelerated
python promptc.py build src/similarity.prompt --instance accelerated
python build/similarity/accelerated/similarity.py 1,2 4,6
```

The expected result is `25`. The build links the wrapper and C++
implementation into a local Python extension. With all toolchains installed,
`python check_all.py` runs the driver tests, examples and mixed-language
checks and compares the three Relay exports byte for byte.

### Generate or replay a candidate

```sh
python promptc.py test src/jobs.prompt --instance rust
python promptc.py accept-authored src/jobs.prompt --instance rust
python promptc.py regenerate src/jobs.prompt --instance rust --model MODEL
python promptc.py regenerate src/jobs.prompt --instance cpp --fixture response.json
```

Replace `MODEL` with an installed model name. A fixture supplies the model's
response for one instance. For split C++ use a JSON object with string keys
`hpp` and `cpp`, each containing the complete text of the corresponding
file. The hybrid signal library also expects one string for each private
filename in the native table, including the header. A single snapshot
includes the complete set of files. Single-file implementations use raw source.

Generation includes the AST, direct dependency interfaces, selected settings
and relevant native test clients. Tests execute candidate code under your
account. Use trusted inputs and one writer at a time.

Python runs embedded examples directly. Optional `name.rules.py` or
`rules.py` scripts receive the staged path. Native examples need an adapter
such as [jobs.native.py](src/jobs.native.py) or the
[shared collection runner](stl/collections.native.py). It receives the
executable path and language as arguments and the AST on standard input.
Libraries can supply `name_test.rs` and `name_test.cpp` clients.

### Try an unregistered language

```sh
python promptc.py build src/vectors.prompt --target zig --model MODEL
```

An explicit model or fixture produces an unverified source draft in
`build/drafts/zig/vectors.zig`. The driver leaves existing snapshots alone.
Compiling and testing that language requires adding a backend.

### Migrate earlier projects

Replace `Struct` or `Type` with `Class` and put fields and properties under
`Fields`. Move each target or mixed profile into its own `instance.toml`
and select it with `--instance`. Older standalone prompts with a `Language`
header still use adjacent outputs and bypass the workspace type checks.

## Play the games

### Relay

```sh
python promptc.py build src/relay.prompt
python build/relay/python/relay.py
```

The game writes `relay.html` and opens it in a browser. To save a standalone
offline copy, run `python build/relay/python/relay.py --export relay.html`.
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
python build/2048/python/2048.py
```

Play on a desktop with Tkinter. Move with arrows or WASD. Restart at any
time or continue after reaching 2048. Rust and C++ builds launch the
[shared Tk display](src/2048_ui.py) through Python. Each native engine owns
the board, score, random placement and moves. Use its `--play` mode to send
commands on standard input and receive JSON frames without a display.

## Minimize a Boolean function

```sh
python promptc.py build src/quine_mccluskey.prompt
python build/quine_mccluskey/python/quine_mccluskey.py 3 --ones 1 3 7 --dc 5 --details
```

Allowing row 5 completes the odd rows. The answer is `C`, the least
significant bit. The exact search minimizes term count, then literal count,
then the sorted mask tuple. The reference suite covers 7,171 cases. Search
can grow exponentially. Native minterm numbers are unsigned
64-bit integers. See E. J. McCluskey Jr.,
[Minimization of Boolean Functions](https://fab.cba.mit.edu/classes/862.22/notes/computation/McCluskey-1956.pdf)
(1956) for the method and the first two criteria.
