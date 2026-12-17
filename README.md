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
python promptc.py bindings src/signal_report.prompt --instance hybrid
python promptc.py verify src/signal_report.prompt --instance hybrid
python check_all.py --list-sources
python check_all.py --source-only
```

Use `--list-sources` to find the prompt for each source file.
`--source-only` checks the specification coverage, saved ASTs, public
interfaces, language bindings and snapshot hashes. A source snapshot
records the exact files under review. To exercise an implementation,
use `test`. To record a revision after running its tests, use
`accept-authored`.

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

These 16 portable modules contain 74 examples shared by Python, Rust
and C++. Three additional modules have individual C, assembly and CUDA
targets in the hybrid signal project. Each contains three examples.
The [accelerated similarity instance](generated/similarity/accelerated)
shares the vector and distance examples with its single-language versions.

## One program in five languages

The [hybrid signal report](generated/signal_report/hybrid) measures one
channel of signed 16-bit PCM audio. For example, the Python program makes
one call to analyze four samples.

```python
import signal_ops

metrics = signal_ops.analyze(samples=[-3, 1, 1, -2])
```

The [Python binding prompt](bindings/signal_ops.prompt) exposes `Metrics`
and `analyze`, allows keyword arguments and releases the Python GIL during
the native call. The [generated wrapper](generated/signal_report/hybrid/signal_ops.bind.cpp)
converts the input to a C++ vector. C++ hands the same buffer and its
length to three routines through the [private C ABI](generated/signal_report/hybrid/signal_ops.abi.h).

```mermaid
flowchart TD
    python["Python · signal_report"] -->|pybind11| cpp["C++ · signal_ops"]
    cpp -->|signal_extrema| c["C · extrema"]
    cpp -->|signal_variation| asm["x86-64 assembly · variation"]
    cpp -->|signal_energy_cuda| cuda["CUDA · energy"]
```

| Module prompt | Implementation | Contribution for `[-3, 1, 1, -2]` |
| --- | --- | --- |
| [signal_report.prompt](src/signal_report.prompt) | [Python](generated/signal_report/hybrid/signal_report.py) | Format `min=-3 max=1 variation=7 energy=15` |
| [signal_ops.prompt](src/signal_ops.prompt) | [C++](generated/signal_report/hybrid/signal_ops.cpp) | Check the range and return the four fields of [Metrics](generated/signal_report/hybrid/signal_ops.hpp) |
| [extrema.prompt](src/extrema.prompt) | [C](generated/signal_report/hybrid/extrema.c) | Find the minimum `-3` and maximum `1` |
| [variation.prompt](src/variation.prompt) | [Assembly](generated/signal_report/hybrid/variation.S) | Sum the absolute differences between neighbors, `4 + 0 + 3 = 7` |
| [energy.prompt](src/energy.prompt) | [CUDA](generated/signal_report/hybrid/energy.cu) | Sum the squared samples on the GPU, `9 + 1 + 1 + 4 = 15` |

The caller handles empty input by returning four zeros. Nonempty channels
require a CUDA device. The kernel accumulates 64-bit sums across each warp,
combines them within each block and performs one atomic addition per block.
The C++ caller reports GPU failures to Python. For a CPU-only implementation,
select a different instance of the same project.

### Choose the language of each module

The [hybrid instance](generated/signal_report/hybrid/instance.toml) names
the entry point, assigns one language to each module and gives each caller
its own bindings. Every C, assembly or CUDA module has a prompt, a source
file, a test client and an independent lock. A C ABI binding names the
symbol the caller uses. A pybind11 binding names a prompt that selects the
Python API.

```toml
[instance]
entry = "signal_report"

[modules]
signal_report = "python"
signal_ops    = "cpp"
extrema       = "c"
variation     = "assembly"
energy        = "cuda"

[bindings.signal_report]
signal_ops = { via = "pybind11", prompt = "bindings/signal_ops.prompt" }

[bindings.signal_ops]
extrema   = { via = "c-abi", symbol = "signal_extrema" }
variation = { via = "c-abi", symbol = "signal_variation" }
energy    = { via = "c-abi", symbol = "signal_energy_cuda" }

[targets.python]
version = "3.12"

[targets.cpp]
standard = "c++20"

[targets.c]
standard = "c11"

[targets.assembly]
arch = "x86_64"
abi = "sysv"

[targets.cuda]
arch = "native"
standard = "c++17"
```

`Uses: signal_ops` declares the report's public dependency. The three
private modules belong to this instance's implementation of `signal_ops`.
A caller outside the library uses `analyze`. Private modules cannot be
imported through `Uses`. The ABI header specifies the exact argument types,
return types and linkage. The [header prompt](specs/generated/signal_report/hybrid/signal_ops.abi.h.prompt)
describes the contract shared by the four native languages.

### Inspect and snapshot each module without a GPU

The `bindings` command walks the calls from the selected entry point and
shows the languages, symbols and wrapper or header at each boundary.

```sh
python promptc.py bindings src/signal_report.prompt --instance hybrid
python promptc.py check bindings/signal_ops.prompt --instance hybrid
python promptc.py verify src/extrema.prompt --target c
python promptc.py verify src/variation.prompt --target assembly
python promptc.py verify src/energy.prompt --target cuda
python promptc.py verify src/signal_report.prompt --instance hybrid
```

After editing a module, snapshot it before its callers. For a complete
source refresh, use this order.

```sh
python promptc.py snapshot src/extrema.prompt --target c
python promptc.py snapshot src/variation.prompt --target assembly
python promptc.py snapshot src/energy.prompt --target cuda
python promptc.py snapshot src/signal_ops.prompt --instance hybrid
python promptc.py snapshot src/signal_report.prompt --instance hybrid
```

For instance, changing `energy.cu` requires refreshing the
[energy lock](generated/signal_report/hybrid/energy.lock.json), the
[library lock](generated/signal_report/hybrid/signal_ops.lock.json) and
the [host lock](generated/signal_report/hybrid/signal_report.lock.json).
The [extrema lock](generated/signal_report/hybrid/extrema.lock.json) and
[variation lock](generated/signal_report/hybrid/variation.lock.json) stay
valid when their own inputs are unchanged. Each private module pins
its C ABI symbol, shared header and test client. Editing the shared header
affects all three private modules. The host pins the pybind11 prompt
and generated wrapper.

### Run all five languages together

For the complete hybrid instance, use Linux x86-64, Python 3.12+ with
development headers, pybind11, C11 and C++20 compilers, the CUDA toolkit
and an NVIDIA GPU. The assembly uses the System V AMD64 calling convention.
The CUDA architecture defaults to `native`. To choose a specific architecture,
set `arch` in `[targets.cuda]`, for example `"sm_90"`. Override the tools
with `CC`, `CXX`, `NVCC` and `AR` as needed.

```sh
python -m pip install pybind11==3.1.0
python promptc.py build src/signal_report.prompt --instance hybrid
python build/signal_report/hybrid/signal_report.py -3 1 1 -2
```

The expected output is `min=-3 max=1 variation=7 energy=15`. To compare
against the portable Python implementation, run
`python generated/signal_report/python/signal_report.py -3 1 1 -2`.

To isolate a single native module, `build` produces its object file.
`test` links that module with its own C++ client and checks the prompt's
examples. Each client accepts whitespace-separated samples and writes
the result as JSON.

| Target | Test client | Example command |
| --- | --- | --- |
| `c` | [extrema_test.cpp](src/extrema_test.cpp) | `python promptc.py test src/extrema.prompt --target c` |
| `assembly` | [variation_test.cpp](src/variation_test.cpp) | `python promptc.py test src/variation.prompt --target assembly` |
| `cuda` | [energy_test.cpp](src/energy_test.cpp) | `python promptc.py test src/energy.prompt --target cuda` |

```sh
python promptc.py build src/energy.prompt --target cuda
python promptc.py test src/signal_ops.prompt --instance hybrid
python promptc.py test src/signal_report.prompt --instance hybrid
```

The library test uses [signal_ops_test.cpp](src/signal_ops_test.cpp).
The report test exercises both the Python binding and the host. With
all toolchains installed, `python check_all.py --with-cuda` additionally
compares GPU results with an independent Python calculation at warp and
block boundaries and beyond one full grid. The default suite skips GPU
execution.

## Find the prompt for a source file

Run `python check_all.py --list-sources` to see the mapping. Module
specifications in [src](src) and [stl](stl) describe the public API and
behavior across applicable instances. A [binding prompt](bindings)
describes the generated wrapper. Other source files have a companion
prompt in [specs](specs). Mirror the workspace-relative source path,
keep its extension and append `.prompt`.

Each source file has exactly one specification. A module prompt can serve
several implementations. For a split C++ pair, the module prompt describes
the `.cpp` file and a companion describes the `.hpp` interface. A header-only
STL module maps its own prompt directly to the `.hpp` file. The coverage
check also sees new files before you add them to Git. It flags missing,
duplicate and orphaned specifications. Build outputs, local environments
and caches are excluded.

| Role | Source | Companion prompt |
| --- | --- | --- |
| Script | [promptc.py](promptc.py) | [promptc.py.prompt](specs/promptc.py.prompt) |
| Test | [energy_test.cpp](src/energy_test.cpp) | [energy_test.cpp.prompt](specs/src/energy_test.cpp.prompt) |
| Header | [signal_ops.hpp](generated/signal_report/hybrid/signal_ops.hpp) | [signal_ops.hpp.prompt](specs/generated/signal_report/hybrid/signal_ops.hpp.prompt) |
| Header | [signal_ops.abi.h](generated/signal_report/hybrid/signal_ops.abi.h) | [signal_ops.abi.h.prompt](specs/generated/signal_report/hybrid/signal_ops.abi.h.prompt) |
| Asset | [relay.template.html](src/relay.template.html) | [relay.template.html.prompt](specs/src/relay.template.html.prompt) |

Start a companion prompt with its role and exact source path. Follow it
with an English `Behavior` section and at least one `Given` and `Expect`
example. Here is a minimal test specification.

```text
Test: src/energy_test.cpp
  Behavior:
    Read signed PCM samples, call signal_energy_cuda and print the
    energy as a JSON integer followed by a newline.
  Examples:
    Given:
      stdin: "-3 1 1 -2"
    Expect:
      stdout: "15\n"
```

Use `ast` to inspect the parsed specification. Use `check` to validate
its syntax and verify the source path. These examples describe expected
behavior. The module test commands exercise the implementations.

```sh
python promptc.py ast specs/src/energy_test.cpp.prompt
python promptc.py check specs/generated/signal_report/hybrid/signal_ops.abi.h.prompt
python check_all.py --source-only
```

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
module access, and the driver checks direct dependency references in
Python, Rust and C++. For C ABI calls the driver checks the symbol
declaration in the shared header, the native definition and the C++ call.
The [public API tests](test_public_api.py) cover attempts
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
List portable modules under `modules`. The optional `private` list
identifies implementation modules available to mixed instances.

```toml
[workspace]
default = "python"

[projects.similarity]
modules = ["vectors", "similarity"]

[projects.signal_report]
modules = ["signal_ops", "signal_report"]
private = ["extrema", "variation", "energy"]
```

Every `generated/<project>/<instance>/` directory has its own
`instance.toml`, sources and locks. A single-language instance sets
`target` in the `[instance]` table. A mixed instance sets `entry`, then
chooses a language for each module in `[modules]`. Its
`[bindings.<caller>]` tables specify how calls cross language boundaries.

| Similarity instance | Settings | Source files |
| --- | --- | --- |
| Python | [instance.toml](generated/similarity/python/instance.toml) | [similarity.py](generated/similarity/python/similarity.py), [vectors.py](generated/similarity/python/vectors.py) |
| Rust | [instance.toml](generated/similarity/rust/instance.toml) | [similarity.rs](generated/similarity/rust/similarity.rs), [vectors.rs](generated/similarity/rust/vectors.rs) |
| C++ | [instance.toml](generated/similarity/cpp/instance.toml) | [similarity.hpp](generated/similarity/cpp/similarity.hpp), [similarity.cpp](generated/similarity/cpp/similarity.cpp), [vectors.hpp](generated/similarity/cpp/vectors.hpp), [vectors.cpp](generated/similarity/cpp/vectors.cpp) |
| Accelerated | [instance.toml](generated/similarity/accelerated/instance.toml) | [similarity.py](generated/similarity/accelerated/similarity.py), [vectors.hpp](generated/similarity/accelerated/vectors.hpp), [vectors.cpp](generated/similarity/accelerated/vectors.cpp), [vectors.bind.cpp](generated/similarity/accelerated/vectors.bind.cpp) |

The driver discovers instances by their `instance.toml` files. Use
`--instance accelerated` or `--instance hybrid` to select one by name.
Use either `--instance` or `--target` in a single command.

- For a public module, omitting both options selects the workspace default.
  `--target all` selects single-language instances. `--instance all` also
  includes mixed instances.
- For a private module, `--target c`, `--target assembly` or `--target cuda`
  finds the instance that provides it in that language. If more than one
  instance matches, select one by name. A private module must be a library
  with one function named after the module, no imports and one C++ caller.

Python, Rust, C, assembly and CUDA modules each have a single implementation
file per instance, using `.py`, `.rs`, `.c`, `.S` and `.cu` respectively.
A split C++ module has a public `.hpp` and an implementation `.cpp` under
one lock.
The [C++ collections](generated/stl/cpp/instance.toml) set
`layout = "header-only"` so their template definitions are available to
callers. Collection modules live under `_stl/` to avoid shadowing Python's
`queue` module. Local build outputs go to `build/<project>/<instance>/`.

Python's version is a minimum for the active interpreter. The driver uses
the configured Rust edition, C/C++ standards, assembly architecture and
ABI, and CUDA architecture and C++ standard when planning builds.
Optional `guidance` in each target table goes into the model request. `Requires` names capabilities such as graphics or
keyboard input. If an instance lists capabilities, they must cover every
requirement. Settings named after a requirement tell the model how to
implement it, as in the [2048 Python instance](generated/2048/python/instance.toml).

## Configure Python bindings

The [accelerated instance](generated/similarity/accelerated/instance.toml)
runs the `similarity` entry module in Python and its dependency `vectors`
in C++. The caller owns the binding. The prompt path is relative to the
workspace root.

```toml
[instance]
entry = "similarity"

[modules]
similarity = "python"
vectors = "cpp"

[bindings.similarity]
vectors = { via = "pybind11", prompt = "bindings/vectors.prompt" }

[targets.python]
version = "3.12"

[targets.cpp]
standard = "c++23"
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
python promptc.py check bindings/vectors.prompt --instance accelerated
python promptc.py bindings src/similarity.prompt --instance accelerated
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
in Git, along with any [companion prompts](specs). Refresh the saved AST
review copies whenever a module or binding prompt changes.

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
| `bindings` | Show the selected instance's cross-language calls and their binding choices. |
| `verify` | Check source, interface and lock contents offline. |
| `snapshot` | Check existing source and update its lock without compiling or running tests. |
| `test` | Exercise the implementation without replacing its lock. |
| `accept-authored` | Test an existing implementation and write its lock. |
| `build` | Verify, stage dependencies and assets, and build the selected instance. |
| `regenerate` | Ask a local Ollama model for source or replay a saved response. Test the candidate before replacing the source and lock. |

For the portable instances, use Python 3.12+, a Rust compiler supporting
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

### Run the two-language similarity example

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
file. Single-file modules, including C, assembly and CUDA, use raw source.
Regenerate each private module separately before updating its caller.

Generation includes the AST, direct dependency interfaces, selected settings
and relevant native test clients. For split C++, the model also receives
the companion header specification when present. For a C ABI binding, it receives the
shared header and the selected symbol or links. Tests execute candidate code
under your account. Use trusted inputs and one writer at a time.

Python runs embedded examples directly. Optional `name.rules.py` or
`rules.py` scripts receive the staged path. Rust and C++ examples use an adapter
such as [jobs.native.py](src/jobs.native.py) or the
[shared collection runner](stl/collections.native.py). It receives the
executable path and language as arguments and the AST on standard input.
Libraries can supply `name_test.rs` and `name_test.cpp` clients. The
private signal modules use their individual C++ clients directly.

### Try an unregistered language

```sh
python promptc.py build src/vectors.prompt --target zig --model MODEL
```

An explicit model or fixture produces an unverified source draft in
`build/drafts/zig/vectors.zig`. The driver leaves existing snapshots alone.
Compiling and testing that language requires adding a backend.

### Migrate earlier projects

Replace `Struct` or `Type` with `Class` and put fields and properties under
`Fields`. Give each instance its own `instance.toml`. For a mixed instance,
move language assignments into `[modules]` and group the bindings under
each caller. Give each private module a prompt, a target and a C ABI
symbol. See the [five-language example](#one-program-in-five-languages)
for a complete configuration. Older standalone prompts with a `Language`
header still use adjacent outputs and bypass workspace type checks.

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
