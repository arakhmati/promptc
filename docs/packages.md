# Projects and packages

Start with a directory that does not exist yet. The last path component
is the module name, so use an identifier like `my_game`. These commands
assume `promptc` is on the path. You can also invoke the driver by its
absolute path with Python.

```sh
promptc new my_game
cd my_game
promptc check
promptc generate
promptc test
promptc benchmark
promptc build
python3 build/my_game/python/my_game.py
```

The sample prints `42`. Its Python implementation, per-file prompts,
32 seeded checks, independent reference, benchmark, ASTs and initial
source snapshot are ready to inspect. The first generate command reuses
the supplied implementation. The benchmark runs 25 measurements of
`double(21)` after three warmups and writes a report to
`build/my_game/python/my_game.bench.json`.

`[project].entry` in `promptc.toml` selects the default prompt, including
when you invoke the CLI in a subdirectory. Existing workspaces can keep
specifying a prompt on the command line.

## Import a local library

From the app directory, create a sibling and register it.

```sh
promptc new ../physics --library
promptc add physics --path ../physics --version 0.1
promptc install
```

The shorthand `promptc add physics` checks `packages/physics`, then
`../physics`. There is no registry lookup. For a checked-in library under
`packages/physics`, you can use the following shorthand in `promptc.toml`
and run `promptc lock`.

```toml
[dependencies]
physics = "0.1"
```

The library publishes a typed `double` function. Add the following after
`Package: my_game` in the application prompt to import it.

```text
Uses:
  physics: double
```

Use `import physics` and call `physics.double(value)` in the Python
implementation. Update the file prompt when changing the intended
behavior. Then run `promptc accept-authored` to validate and pin that
change. External packages expose only public names.

A package currently exports one standalone `Module: library` entry named
after the package. It can provide Python, Rust or split or header-only
C++ implementations. The library cannot itself use another prompt module.
Keep multi-module graphs together in a workspace. Package names must be
distinct from sibling modules.

## Pin versions and Git revisions

A Git dependency can point at a local repository or a remote URL.

```sh
promptc add geometry --git ../geometry --rev v1.2.3 --version 1.2
```

A version requirement is a numeric prefix. `1` accepts the entire major
series, `1.2` accepts any patch of that minor version, and `1.2.3` is exact.
The library declares its version as three integers in `[project].version`.
Changing the public API requires changing that version.

Commit `promptc.toml` and `promptc.lock` together. The lock records exact
commits, manifest and module hashes, a public interface hash, implementation
choices, and hashes for source files, settings and their prompts.

- `add` resolves the new dependency while checking existing pins.
- `install` verifies the lock and restores missing Git checkouts beneath
  `build/.promptc` using their pinned commits. Local paths must still exist.
- `lock` resolves the declared sources again. Review changes before
  committing. Use this to advance a branch or record a local edit.
- `check`, `plan` and builds resolve imports offline. A changed package
  needs review and a refreshed lock before it can be used.

The caller normally selects the package instance matching its target.
For a different implementation of the same target, add this table to
the **caller's** `instance.toml`.

```toml
[dependencies]
physics = "fast"
```

This selects `generated/physics/fast/instance.toml` inside the library.
The caller's module snapshot pins that choice.

## Use an existing C shared library from Python

A package can supply a precompiled implementation with a typed public
contract. For a package named `mathlib`, use this entry in
`src/mathlib.prompt`.

```text
Module: library

Public Pure Function fabs:
  Inputs:
    value: float64
  Returns: float64
  Behavior:
    Return the absolute value.
  Examples:
    Given:
      value: -2.5
    Expect:
      result: 2.5
```

The package's `bindings/mathlib.prompt` lists the permitted C symbols.

```text
Binding mathlib:
  Functions:
    fabs
```

Configure the package's `generated/mathlib/system/instance.toml` with
paths relative to the library root.

```toml
[instance]
target = "python"

[precompiled]
library = "vendor/libm.so"
prompt = "bindings/mathlib.prompt"
```

Use a trusted binary for the deployment platform, with the correct ABI
and a license that permits your use. Register the package and select
`mathlib = "system"` under the caller's `[dependencies]` in its instance.
The driver stages the verified binary beside a Python ctypes adapter.
The binding must list all public functions with the same names. Use named
arguments and scalar boolean, signed or unsigned integer, float32 or
float64 signatures. `integer` maps to signed 64-bit and `real` to double.
A return type of `none` maps to void. No aliases, pointers, structs,
generics or defaults are supported on this bridge. The package lock
captures both binary and binding bytes. Tests and running the program
can load native code, so review the sources and library before executing.
