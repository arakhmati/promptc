# PromptC guide

[Back to the quickstart](../README.md) · [Application contracts](application-contracts.md) · [Language profiles](targets.md)

Run the commands below from the repository root unless a step changes directories.

Maintain a program in English with a typed interface and executable examples.
PromptC parses each `.prompt` into a JSON abstract syntax tree (AST). Write
the implementation yourself or generate it with a local model. Save the
exact source, settings and lock files in Git so another checkout can verify
the same revision offline.

## Try PromptC 0.3

Use Python 3.12 or newer for the repository examples. The standalone
driver also supports Python 3.11. In a virtual environment, install this
checkout to get the `promptc` command, or run `python3 -B promptc.py`
from this directory.

```sh
python3 -m pip install -e .
promptc new ../my_game
cd ../my_game
promptc check
promptc generate
promptc test
promptc benchmark
promptc snapshot
promptc verify
```

The starter already has a Python implementation, examples and a lock.
An unchanged generation reuses the accepted source. For a new behavior
use `promptc generate --model MODEL` with a local Ollama model, or edit the
implementation and run `promptc accept-authored`. A source-only snapshot
records files without running them. Commit the prompts, saved ASTs,
implementation files and locks together.

| Feature | Where to start |
| --- | --- |
| Git review and per-function snapshots | [Review an edit](changes.md) |
| Ownership, mutation, effects and generic traits | [Declare a contract](ownership.md) |
| Project scaffolding, Git or local libraries and native bindings | [Manage packages](packages.md) |
| Language profiles, toolchains and custom targets | [Choose a language](targets.md) |
| Executable scenarios, formulas, timing limits and reproducible applications | [Audit an application](application-contracts.md) |
| Browser engines and WebAssembly | [Build four editions of Tidelock](web-engines.md) |

## Audit an application

Follow the [payments example](application-contracts.md) to split
a prompt into sections, check formulas against observed results, test
scenarios and measure response times. The guide also shows how to
rebuild a release from a pinned archive and detect changes in behavior.

## Add another language

The registry ships with 28 profiles. List available commands and example
runners, or add a new instance to a project created by `promptc new`.

```sh
promptc targets
promptc targets --target typescript --json
promptc type 'Map[text, List[integer]]' --target go
promptc add-target --target js
promptc plan --target js
promptc generate --target js --model MODEL
promptc test --target js
```

Install the target toolchain separately. Profiles describe commands, type
spellings and generation guidance. Python, Rust and C++ have dedicated
drivers. JavaScript and TypeScript use Node for examples. Other languages
can opt into [JSON calls or a test command](targets.md). A project can
register a new profile in TOML without editing the compiler.

## Play Tidelock

From the repository root, start a match or export the offline game.

```sh
python3 -B play_tidelock.py
python3 -B play_tidelock.py --export Tidelock.html
```

Command three squadrons against the computer. The [simulation](../src/battle.prompt)
moves 300 units across a map with bridges and ridges. Each team's influence
fills one plane of a `Tensor[integer, 2, H, W]`. The two planes determine
damage and control of three relays. Reach 450 points to win. The offline
export defaults to JavaScript. [Browser builds](web-engines.md) can
also embed Rust or C++ WebAssembly, or load Python through Pyodide.
The loopback launcher can run a JavaScript, Python, Rust, C++ or
[mixed CPU engine](../generated/tidelock/hybrid/instance.toml). Inspect the
bindings without building the engine.

```sh
python3 -B promptc.py bindings src/tidelock.prompt --instance hybrid
python3 -B promptc.py plan src/tidelock.prompt --instance all
```

## Play Emberline

From the repository root, use Python 3.12 or newer.

```sh
python3 -B play_emberline.py
```

The [launcher](../play_emberline.py) serves the game on `127.0.0.1` and opens
your browser. Run `python3 -B play_emberline.py --no-browser` to print the
URL without opening it. Add `--port 8080` to choose a port. Stop the
server with Ctrl+C. **Python is the default engine.**
The launcher checks available engines with a known move. You can switch
between them mid-game. Missing or failing engines stay disabled with a
reason. The launcher builds engines only when you pass `--build`.

Click a land cell or aim with the arrow keys and press Enter or Space.
One drop cools the target by six and its four neighbors by three. Fire then
spreads, with extra heat downwind. Get every cell below four before a
cabin reaches five or you run out of water. Press **U** to undo and **R**
to restart. Try the hint button when a drop has an unexpected effect.

| Engine | Where each turn runs | Local requirements |
| --- | --- | --- |
| [Python](../generated/emberline/python) | Python with an optional NumPy path for large grids | Python 3.12+ |
| [Rust](../generated/emberline/rust) | Rust executable | Rust with edition 2021 support to build |
| [C++](../generated/emberline/cpp) | C++ executable | C++20 compiler to build |
| [Hybrid](../generated/emberline/hybrid) | Python calls C++ through pybind11, then C++ calls CUDA | Python development headers, pybind11, C++20, CUDA toolkit and compatible NVIDIA GPU |

To build optional engines before playing, name the ones you want.
A bare `--build` requests all three. Use `--backend` to choose
the starting engine. The launcher reports a failure if that choice
cannot run.

```sh
python3 -B play_emberline.py --build rust cpp
python3 -B play_emberline.py --build hybrid --backend hybrid
```

To play offline, export one HTML file and open it in a browser. This version
runs the simulation in JavaScript and needs no server.

```sh
mkdir -p build
python3 generated/emberline/python/emberline.py --export build/Emberline.html
```

For one reproducible turn, pass `--step WIND ROW COLUMN` and a grid on
standard input. Coordinates start at zero. Wind values `0` through `4`
mean calm, north, east, south and west. This example prints `[[6, 4, -1, 2]]`.

```sh
printf '5 0 -1 9\n' | python3 -B generated/emberline/python/emberline.py --step 2 0 3
```

The [game contract](../src/emberline.prompt) defines water drops and scoring.
The [forecast contract](../src/wildfire.prompt) defines fire spread. The
[launcher prompt](../specs/play_emberline.py.prompt) specifies how the browser
discovers engines with `GET /backends` and sends moves to `POST /step`.

## Inspect a program

These commands use the checked-in files. They need no model, native compiler
or GPU.

```sh
python3 -B promptc.py --version
python3 -B promptc.py ast src/wildfire.prompt --function forecast
python3 -B promptc.py check src/emberline.prompt
python3 -B promptc.py bindings src/emberline.prompt --instance hybrid
python3 -B promptc.py plan src/emberline.prompt --instance hybrid --json
python3 -B promptc.py verify src/emberline.prompt --instance hybrid
python3 -B check_all.py --list-sources
python3 -B check_all.py --source-only
```

In v0.3.0, `ast` shows the parsed program, `check` resolves names and
types, and `verify` compares an instance against its saved locks. The
repository-wide `--source-only` command also checks prompt coverage, saved
ASTs, public interfaces and bindings. A lock labeled `source-only`
pins the files without executing them. A `tested` lock records a successful run
of the module's configured checks.

## One prompt per source file

A **portable contract** in [src](../src) or [stl](../stl) defines the behavior
shared by all implementations of a module. Each programming-language file
has its **own file prompt** as well. For example, the same
[wildfire contract](../src/wildfire.prompt) and [AST](../src/wildfire.ast.json)
apply to these distinct implementations.

| Source | Dedicated prompt | What the prompt describes |
| --- | --- | --- |
| [Python](../generated/emberline/python/wildfire.py) | [wildfire.py.prompt](../specs/generated/emberline/python/wildfire.py.prompt) | Scalar and tiled forecasts |
| [Rust](../generated/emberline/rust/wildfire.rs) | [wildfire.rs.prompt](../specs/generated/emberline/rust/wildfire.rs.prompt) | Borrowed rows and an owned result |
| [C++](../generated/emberline/cpp/wildfire.cpp) | [wildfire.cpp.prompt](../specs/generated/emberline/cpp/wildfire.cpp.prompt) | CPU implementation |
| [C++ header](../generated/emberline/cpp/wildfire.hpp) | [wildfire.hpp.prompt](../specs/generated/emberline/cpp/wildfire.hpp.prompt) | Public declaration |
| [Hybrid C++](../generated/emberline/hybrid/wildfire.cpp) | [wildfire.cpp.prompt](../specs/generated/emberline/hybrid/wildfire.cpp.prompt) | Flattening and reshaping a GPU request |
| [C ABI header](../generated/emberline/hybrid/wildfire.abi.h) | [wildfire.abi.h.prompt](../specs/generated/emberline/hybrid/wildfire.abi.h.prompt) | Private memory layout and error handling |

Mirror the full source path under [specs](../specs) and append `.prompt`,
including the original extension. Start with the role and exact path.
Use `Source` for the module output, including a header-only collection,
`Header` for a separate header, or `Script`, `Test` and `Asset` for support
files. Include English behavior and at least one example. For instance,
[this test client](../src/energy_test.cpp) has a
[dedicated prompt](../specs/src/energy_test.cpp.prompt) of this form.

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

The four generated pybind11 wrappers use their own binding prompts
directly. Each prompt selects the declarations exposed to Python.

| Binding prompt | Generated wrapper | Python API |
| --- | --- | --- |
| [vectors.prompt](../bindings/vectors.prompt) | [vectors.bind.cpp](../generated/similarity/accelerated/vectors.bind.cpp) | `dot` and `add` |
| [signal_ops.prompt](../bindings/signal_ops.prompt) | [signal_ops.bind.cpp](../generated/signal_report/hybrid/signal_ops.bind.cpp) | `Metrics` and `analyze` |
| [wildfire.prompt](../bindings/wildfire.prompt) | [wildfire.bind.cpp](../generated/emberline/hybrid/wildfire.bind.cpp) | `forecast` |
| [battle.prompt](../bindings/battle.prompt) | [battle.bind.cpp](../generated/tidelock/hybrid/battle.bind.cpp) | `advance` |

Browser games keep markup and JavaScript in separate files. The
exporter inlines the selected scripts into the template at build time.

| Game | HTML | HTML prompt | JavaScript | JavaScript prompt |
| --- | --- | --- | --- | --- |
| Tidelock | [Template](../src/tidelock.template.html) | [Layout](../specs/src/tidelock.template.html.prompt) | [Client](../src/tidelock.js) | [Chart and playback](../specs/src/tidelock.js.prompt) |
| Emberline | [Template](../src/emberline.template.html) | [Layout](../specs/src/emberline.template.html.prompt) | [Client](../src/emberline.js) | [Interaction and simulation](../specs/src/emberline.js.prompt) |
| Relay | [Template](../src/relay.template.html) | [Layout](../specs/src/relay.template.html.prompt) | [Client](../src/relay.js) | [Controls and playback](../specs/src/relay.js.prompt) |

`check_all.py --list-sources` checks the mapping before printing it,
including new files outside Git. Missing, duplicate, reused and orphaned
prompts fail the check. Build directories, caches and local environments
are excluded. File prompt examples document the file's job. Module
examples and test suites provide the executable checks.

### Configuration files

Configuration files may use any format and need no companion prompt.
For example, the instance TOMLs, lock files and JSON tuning reports are
already outside the source inventory. If a tool uses a programming-language
extension for configuration, identify it by its exact project-relative
path in `promptc.toml` under the existing `[workspace]` table.

```toml
configuration_files = ["tools/vite.config.js", "tools/settings.py"]
```

This only classifies files for prompt coverage. The tool that owns the
configuration reads it. The example paths above are illustrative.

## Write a portable contract

Use two spaces per indentation level. Keep types and section headings
structured and write the behavior in ordinary English. For example, this
shortened forecast contract uses the same dimensions for input and output.

```text
Module: library
Package: emberline

Public Pure Function forecast[H, W]:
  Inputs:
    heat: Tensor[int32, H, W]
    wind: integer
  Returns: Tensor[int32, H, W]
  Behavior:
    Advance every cell from the same original grid. Keep -1 fixed.
    Increase heat at least four by one and cool smaller values by one
    to a floor of zero. Add two for each orthogonal neighbor at least
    five, plus two more if that neighbor is directly upwind. Cap at nine.
    Wind 1, 2, 3 and 4 blows north, east, south and west. Zero is calm.
  Complexity:
    Linear work in the number of cells.
  Examples:
    Given:
      heat: [[0,5,0]]
      wind: 2
    Expect:
      result: [[2,6,4]]
```

`Complexity` is optional guidance. Each example value is one line of JSON.
Check `result` for the entire return value or select fields with paths such
as `board.cells`. For a single class input, `Given` can list its fields
directly. The [2048 contract](../src/2048.prompt) shows scripted choices
and draws for random generators.

### Declarations, imports and visibility

Start every top-level `Class`, `Trait`, `Variant`, `Function`, `Constant` and
`Variable` with exactly one visibility keyword. Put it before `Pure`.
Omitting it is a syntax error, including in older prompts with a
`Language` header. To keep a previously implicit public API, add
`Public` to each of its declarations.

| Visibility | Who can use it | Example |
| --- | --- | --- |
| `Public` | Any importing module | `Public Pure Function forecast[H, W]:` |
| `Internal` | Modules in the same named `Package` | `Internal Class Weather:` |
| `Private` | The declaring module | `Private Constant _MAX_HEAT: integer = 9` |

Class members and variant cases are part of the enclosing contract.
Implementation helpers can stay private without a declaration. A
`Function` heading in an `Implementation` prompt selects an existing
function and inherits its visibility.

Use `Class` with `Fields`, optional read-only `Property` entries, `Behavior`,
`Methods` and `Examples` as needed. Use `Variant` for a value with one
named case, such as `{"Found": 0}` or `{"Missing": null}` in
[lookup](../src/lookup.prompt). Declare module state with `Variable` and
fixed values with `Constant`. Constants require an initializer. Fields
and function inputs can have JSON defaults.

`Uses: stl` imports a direct dependency. The indented form supports a
package qualifier, an alias and a list of selected names.

```text
Package: emberline
Uses:
  emberline.wildfire as fire: forecast
Requires: files, browser
```

- The qualifier checks the sibling module's declared package. The alias
  can qualify imported types. An unambiguous type also works by its short
  name. `Exports` re-exports selected public types, as in the
  [standard library](../stl/stl.prompt).
- `Requires` lists capabilities. If the selected target declares a
  capability list, it must cover every requirement.
- A `Pure Function` depends only on its inputs and fixed constants. It
  preserves arguments and avoids mutable global state, user input and
  output, files, clocks, networking and external randomness. A `Pure`
  method also preserves its receiver. These rules cover helpers.

The driver checks ordinary API references and catches some Python side
effects. Dynamic access and complex native syntax can escape detection.
Passing examples cannot prove purity or correctness.

### Types and the AST

`Tensor[int32, H, W]` has numeric elements and two positive dimensions.
In each example, the first row fixes `W` and the number of rows fixes `H`.
Other inputs and results must agree with those sizes. The next example
can have a different shape. Fixed dimensions such as `Tensor[float32, 3, 4]`
also work. The AST keeps the type spelling and records this structure in
`type_refs`.

```json
{
  "name": "Tensor",
  "arguments": [
    {"name": "int32", "arguments": []},
    {"name": "H", "arguments": []},
    {"name": "W", "arguments": []}
  ]
}
```

```sh
python3 -B promptc.py type 'Tensor[int32, H, W]'
python3 -B promptc.py type 'BinarySearchTree[integer, Queue[text]]' --target rust
```

The first command prints `list[list[int]]`, `Vec<Vec<i32>>` and
`std::vector<std::vector<std::int32_t>>`. The target spellings describe
common representations. Implementations choose their own internal storage.

| Type | Meaning |
| --- | --- |
| `integer`, `real`, `boolean`, `text` | Whole number, real number, truth value, string |
| `int8` through `int64`, `uint8` through `uint64` | Signed and unsigned integers at 8, 16, 32 or 64 bits |
| `float16`, `bfloat16`, `float32`, `float64` | Finite range checks. The two half formats use wider native values without simulated rounding |
| `Array[T, N]`, `Tensor[T, H, W]` | One fixed or symbolic length, or one or more rectangular numeric axes |
| `Buffer[T]`, `View[T]`, `MutableView[T]`, `Reference[T]` | Owned sequence, read-only view, writable view, reference to a value |
| `Optional[T]`, `Result[T, E]`, `none` | Nullable value, one `Ok` or `Err` case, no value |
| `List[T]`, `Tuple[T]`, `Iterator[T]`, `Set[T]` | List, homogeneous tuple, stream, distinct values |
| `Pair[K, V]`, `Map[K, V]` | Two values in order, mapping by key |
| `Callable[A, B, R]`, `TypeOf[T]` | Function with the return type last, type object |
| `any`, `json`, `Random` | Unconstrained value, JSON data, supplied random generator |

Use JSON arrays for sequences and sets. Write expected Python set
results in sorted order. The checker validates literals, ranges, ranks
and shapes. Ownership and borrowing remain the implementation's job.

## Choose an implementation

The [workspace index](../promptc.toml) groups modules into projects.
Each `generated/<project>/<instance>/` folder has its own `instance.toml`,
sources and locks. A single-language instance declares `target`.
A mixed instance names the entry module, assigns a language to each
module and specifies how each caller crosses a language boundary.

- Public modules use the project default, then the workspace default.
  This workspace defaults to Python.
  Use `--target rust` or `--target cpp`
  for another single language. `--target all` selects the single-language
  instances. `--instance all` includes mixed and browser instances.
- Select a mixed instance by name, such as `--instance accelerated` or
  `--instance hybrid`. Choose either `--instance` or `--target` per command.
- A C, Rust, assembly or CUDA module in a C ABI binding is private and has one C++
  caller. It has its own contract, source prompt, test client and lock.
  Use `--target cuda` for a unique matching instance or select one by name.
  Its exact calling convention comes from the private ABI header.
- Split C++ modules put the public API in `.hpp` and the implementation
  in `.cpp` under one lock. The [C++ collections](../generated/stl/cpp/instance.toml)
  use `layout = "header-only"`. Collection modules live in `_stl/` so
  Python's `queue` module remains available.

Here is the [hybrid Emberline configuration](../generated/emberline/hybrid/instance.toml).
Python handles the game, C++ adapts the tensor, and CUDA computes each
cell from the same input grid.

```toml
[instance]
entry = "emberline"

[modules]
emberline = "python"
wildfire = "cpp"
fire_grid = "cuda"

[bindings.emberline]
wildfire = { via = "pybind11", prompt = "bindings/wildfire.prompt" }

[bindings.wildfire]
fire_grid = { via = "c-abi", symbol = "ember_forecast" }

[targets.python]
version = "3.12"

[targets.cpp]
standard = "c++20"

[targets.cuda]
standard = "c++17"
arch = "native"
```

In a [binding prompt](../bindings/wildfire.prompt), select public source names
under `Functions`, `Classes` or `Constants`. A function entry can rename it,
as in `dot as product`. `Arguments: named` allows keyword arguments.
`Arguments: positional` disables them. `Release GIL` lists source function
names to run with Python's global interpreter lock released.

The pybind11 backend handles scalars, simple records, lists, homogeneous
tuples, pairs, maps, optionals, buffers and numeric tensors. Tensor axes
become nested vectors, with no C++ template arguments for symbolic sizes.
Containers cross by value. Other generic functions, variants, mutable
variables, classes with methods or properties, defaults and re-exports
need a different interface.

### One program in five languages

In the [hybrid signal report](../generated/signal_report/hybrid/instance.toml),
a Python caller asks one C++ library for metrics on signed 16-bit audio.
The library passes the same samples to three private modules via the
[C ABI](../generated/signal_report/hybrid/signal_ops.abi.h).

```mermaid
flowchart TD
    python["Python · signal_report"] -->|pybind11| cpp["C++ · signal_ops"]
    cpp -->|signal_extrema| c["C · extrema"]
    cpp -->|signal_variation| asm["x86-64 assembly · variation"]
    cpp -->|signal_energy_cuda| cuda["CUDA · energy"]
```

| Contract | File prompt | Result for `[-3, 1, 1, -2]` |
| --- | --- | --- |
| [extrema](../src/extrema.prompt) | [C](../specs/generated/signal_report/hybrid/extrema.c.prompt) | Smallest `-3` and largest `1` |
| [variation](../src/variation.prompt) | [Assembly](../specs/generated/signal_report/hybrid/variation.S.prompt) | Sum of absolute changes `4 + 0 + 3 = 7` |
| [energy](../src/energy.prompt) | [CUDA](../specs/generated/signal_report/hybrid/energy.cu.prompt) | Sum of squares `9 + 1 + 1 + 4 = 15` |
| [signal_ops](../src/signal_ops.prompt) | [C++](../specs/generated/signal_report/hybrid/signal_ops.cpp.prompt) | A `Metrics` record containing all four values |
| [signal_report](../src/signal_report.prompt) | [Python](../specs/generated/signal_report/hybrid/signal_report.py.prompt) | `min=-3 max=1 variation=7 energy=15` |

Inspect the graph and verify a single module without a GPU. The last
command runs the portable Python version.

```sh
python3 -B promptc.py bindings src/signal_report.prompt --instance hybrid
python3 -B promptc.py verify src/energy.prompt --target cuda
python3 -B generated/signal_report/python/signal_report.py -3 1 1 -2
```

## Plan changes and save snapshots

`plan` reads the selected instance and reports changes in dependency order.
For example, editing [wildfire.python.prompt](../src/wildfire.python.prompt)
affects the Python forecast and its caller. Changing the public signature
can also require regenerating callers in other instances.

```sh
python3 -B promptc.py plan src/emberline.prompt --instance all
python3 -B promptc.py plan src/emberline.prompt --instance python --json
```

| Action | Typical reason |
| --- | --- |
| `reuse` | Inputs and files match the lock |
| `relock` | Only metadata changed, such as a complexity note |
| `retest` | Authored code, examples, tests, assets or compiler changed |
| `relink` | A native dependency changed or a generated wrapper drifted |
| `regenerate` | Missing output, changed API, behavior, target, file prompt or implementation strategy |

To record **authored source without compiling or running tests**, use
`snapshot` on the changed modules, then on their callers. For example,
after editing the GPU forecast, refresh the hybrid instance in this order.

```sh
python3 -B promptc.py snapshot src/fire_grid.prompt --target cuda
python3 -B promptc.py snapshot src/wildfire.prompt --instance hybrid
python3 -B promptc.py snapshot src/emberline.prompt --instance hybrid
python3 -B promptc.py verify src/emberline.prompt --instance hybrid
```

The host snapshot renders its binding wrapper. Locks pin the module prompt,
file prompts, settings, compiler, source, headers, tests, assets and direct
dependency locks as applicable. Refresh the adjacent `.ast.json` review copy
when editing a contract, binding, strategy, test suite or benchmark.

```sh
python3 -B promptc.py ast src/wildfire.prompt > src/wildfire.ast.json
python3 -B check_all.py --source-only
git status --short
```

Commit the changed prompts, ASTs, settings, source, headers, wrappers,
support files and locks together. Build artifacts stay under `build/`.

To **run checks and update stale modules**, use `sync`. It processes
dependencies first, skips unchanged modules and restores the selected
graph's files on failure. A metadata-only update to a source-only lock
can stay source-only. When regeneration is required, use an installed
Ollama model or supply your own edited code with `accept-authored`.

```sh
python3 -B promptc.py sync src/emberline.prompt --instance python
python3 -B promptc.py sync src/emberline.prompt --instance python --model MODEL
```

## Test, build and regenerate

| Command | Effect |
| --- | --- |
| `targets` | Inspect profiles, example runners and missing tools |
| `add-target` | Create the instance TOML and dedicated source prompts for a language |
| `run` | Verify, build and start a program with the selected runner |
| `test` | Run the selected module's examples and configured checks without replacing its lock |
| `accept-authored` | Run those checks on authored source and record the accepted revision |
| `build` | Verify locks, stage sources and assets, and build under `build/<project>/<instance>/` |
| `build --model MODEL` | Run `sync` before building |
| `regenerate` | Generate and check a replacement for one module before publishing it |
| `compare` | Run tests against a separate reference implementation |
| `benchmark`, `tune` | Measure defaults or explore configurations of a standalone Python module |

For example, try the Python implementation of the generic scheduler.
The program prints `save`, `send email`, `print` and `archive` in order.

```sh
python3 -B promptc.py test src/jobs.prompt --instance python
python3 -B promptc.py build src/jobs.prompt --instance python
python3 -B build/jobs/python/jobs.py 2 "send email" 1 save 3 archive 2 print
```

### Generate or replay a candidate

Use an installed model served by Ollama on `127.0.0.1:11434`, or supply
complete responses saved as local files.

```sh
python3 -B promptc.py regenerate src/lookup.prompt --target python --model MODEL --attempts 3
python3 -B promptc.py regenerate src/lookup.prompt --target python \
  --fixture first.py --retry-fixture revised.py --attempts 2
```

Each attempt uses the same specification and tests. After a failed
candidate, the local model receives its previous source and a diagnostic.
`--attempts` includes the first try, defaults to three and accepts one
through ten. Repeat `--retry-fixture` to replay further responses in order.
Failed candidates leave the previous accepted source and lock in place.

Single-file responses contain raw source. Split C++ responses are JSON
objects with complete `hpp` and `cpp` strings. The model receives the
contract AST, direct dependency interfaces, selected settings and available
file specifications. Optional `Implementation` prompts supply function
strategies, JSON configuration and optimization guidance. The driver reads
`module.<target>.prompt` followed by `module.<target>.<arch>.prompt` when
present. See the [Python](../src/wildfire.python.prompt),
[C++](../src/wildfire.cpp.prompt) and [CUDA](../src/fire_grid.cuda.prompt)
examples.

For an unregistered target, `build` with `--target mylang --model MODEL`
writes an unverified draft under `build/drafts/mylang/`. It has no backend
checks or lock. Use trusted models, fixtures and repositories. Candidate
code and test adapters run under your account.

### Compare, benchmark and tune

The [forecast test suite](../src/wildfire.test.prompt) combines a concrete
example with seeded properties. A separate [reference](../src/wildfire.reference.py)
spreads heat outward from each fire. `compare` checks the selected
implementation against that reference on the same generated cases. For
native targets, the test client accepts dimensions, row-major values and
wind as whitespace-separated integers and emits JSON.

```sh
python3 -B promptc.py compare src/wildfire.prompt --instance python
python3 -B promptc.py benchmark src/wildfire.prompt --instance python
python3 -B promptc.py tune src/wildfire.prompt --instance python
```

**Benchmarking and tuning currently require a standalone Python module**
with a verified lock, a pure function, matching `.test.prompt` and
`.bench.prompt` files and an independent reference. The
[benchmark](../src/wildfire.bench.prompt) uses a seeded 128 × 128 grid.
It checks exact results, discards warmups and reports median time, p95
time and calls per second. Local hardware and installed packages affect
which candidates meet the goals. The tiled implementation needs NumPy.

`tune` explores combinations of private scalar settings from `Explore`,
up to 256 combinations. Each candidate must pass correctness checks and
all performance goals. The fastest qualifying median wins. Inspect
`build/emberline/python/wildfire.bench.json` and `wildfire.tune.json`.
By default, measurements leave source and locks untouched. `--apply` runs
the search again, tests and publishes the winner. Then refresh the caller.

```sh
python3 -B promptc.py tune src/wildfire.prompt --instance python --apply
python3 -B promptc.py sync src/emberline.prompt --instance python
```

The [recorded Python run](../benchmarks/emberline-python.json) used Python
3.12.16 and NumPy 2.3.5 on Linux x86-64. The best median in that run was
0.851 ms with 32-row tiles. Tile height affects only the tiled kernel.
The default also uses 32 rows for large grids, so small timing differences
between those runs are expected. Playable maps are 7 × 7 and keep the
scalar path. The optional apply-and-sync check ran in a separate checkout.

### Native toolchains

The full portable suite needs Python 3.12+, Node.js, Rust with edition 2024 support
and a C++23 compiler. Python extensions need interpreter development
headers and pybind11 on Linux or macOS. The five-language example also
requires Linux x86-64 System V, C11, CUDA and a compatible NVIDIA GPU.
Use `RUSTC`, `CXX`, `CC`, `NVCC` and `AR` to override tools.

```sh
python3 -m pip install pybind11
python3 -B promptc.py build src/similarity.prompt --instance accelerated
python3 -B build/similarity/accelerated/similarity.py 1,2 4,6
```

The [accelerated distance example](../generated/similarity/accelerated/instance.toml)
returns `25`. With the appropriate toolchains, run `python3 -B check_all.py`
for the portable tests, Python/C++ integration and Relay export comparison.
Add `--with-cuda` for the hybrid signal report and Emberline checks.
Use `--source-only` for a review without compiling or executing implementations.

## More examples

| Contract | What to look for |
| --- | --- |
| [Job scheduler](../src/jobs.prompt) | `BinarySearchTree[integer, Queue[text]]` preserves arrival order within each priority |
| [Lookup](../src/lookup.prompt) | A generic variant distinguishes a present zero from a missing value |
| [Vectors](../src/vectors.prompt) and [similarity](../src/similarity.prompt) | A Python caller can use the same API with Python or C++ |
| [Quine–McCluskey](../src/quine_mccluskey.prompt) | Exact Boolean minimization with term, literal and lexicographic tie-breaks |
| [Relay](../src/relay.prompt) and [ECS](../src/ecs.prompt) | Two couriers plan from one immutable world, then resolve collisions together |
| [2048](../src/2048.prompt) | A pure slide function, scripted randomness and a [Tk display](../src/2048_ui.py) |

Add `Uses: stl` to access [LinkedList](../stl/linked_list.prompt),
[Stack](../stl/stack.prompt), [Deque](../stl/deque.prompt), [Queue](../stl/queue.prompt)
and [BinarySearchTree](../stl/binary_search_tree.prompt). All start empty and
provide `size()` and `items()`. The tree is unbalanced and visits keys in
ascending order. Each collection prompt demonstrates method calls with a
concrete type and one expected result per call.

```sh
python3 -B generated/quine_mccluskey/python/quine_mccluskey.py 3 --ones 1 3 7 --dc 5 --details
python3 -B generated/relay/python/relay.py --export relay.html
python3 -B generated/2048/python/2048.py
```

The minimizer prints `C` because allowing row 5 completes the odd rows.
Exact search can grow exponentially. See McCluskey's
[Minimization of Boolean Functions](https://fab.cba.mit.edu/classes/862.22/notes/computation/McCluskey-1956.pdf)
for the method.

Open `relay.html` to play. Blue mirrors horizontal moves. Dock both
couriers at once. Use **H** for a hint, **Z** to undo and **R** to restart.
The ECS adapts [arakhmati/ecs](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/ecs/ecs.py)
and its [movement test](https://github.com/arakhmati/ecs/blob/e648e6d12a615608da70721a36d041c456469a67/unit_tests/test_ecs.py).
The [movement system](https://github.com/arakhmati/rogue/blob/154fb6d3905339cb35b76ef98efd4672a36f8fdd/rogue/systems/movement_system.py)
illustrates component queries that tolerate extra components.

For 2048, use a desktop with Tkinter. Move with arrows or WASD. The
Rust and C++ versions also use Python for display and input.

## Check an existing workspace

[File specifications](file-specifications.md) covers shared definitions,
semantic checks, executable examples and Git drift. Start with the existing
mapping check below, then enable only the additional checks you need.

Run `promptc coverage` at the workspace root, or pass a directory as
`promptc coverage path/to/workspace --json`. The JSON result maps each
source to its companion prompt using forward slashes. Both forms exit
with an error if the mapping is incomplete or inconsistent.

For example, a project with a Python file at `src/scale.py` can start
with this file at `specs/src/scale.py.prompt`.

```text
Script: src/scale.py
  Behavior:
    Multiply each element by the scale factor and preserve the input.
  Examples:
    Given:
      values: [2, -3]
      factor: 4
    Expect:
      result: [8, -12]
```

Use the whole filename, including compound extensions like
`template.jinja.cpp`. Describe tests with `Test` and headers with
`Header`. The scan includes uncommitted files, shebang scripts and
registered source extensions. It skips build directories, common local
environments and caches. To exclude optional vendor directories, add
exact workspace-relative paths to `promptc.toml`.

```toml
[workspace]
exclude_directories = ["vendor/third_party"]
```

Do not use globs, parent paths or file names in this list. For individual
settings files with a source extension, use `configuration_files`.
Coverage parses file prompts and application contracts and checks
recorded module, output and file-prompt hashes. Use `verify` for the
complete generated instance lock and `test` or `audit` to run examples.
A file specification alone does not run its examples.
