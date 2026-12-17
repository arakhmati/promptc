# Ownership, effects and traits

## State what a call may change

In this example, the caller keeps the player and the function can change
only the player's health. The example checks both the change and the gold
balance after the call.

```text
Public Class Player:
  Fields:
    health: integer
    gold: integer

Public Function apply_damage:
  Inputs:
    player: Player
    amount: integer
  Modifies:
    player.health
  Returns: none
  Behavior:
    Subtract amount from health, stopping at zero.
  Examples:
    Given:
      player: {"health":9,"gold":15}
      amount: 4
    Expect:
      after.player.health: 5
      after.player.gold: 15
      result: null
```

`Modifies` accepts inputs and module variables. A dotted path can follow
nested writable fields, including fields on generic classes. Properties are
read-only. The path grants permission without requiring a change on every
call. To check the entire argument, write `after.player`. The Python runner
evaluates these expectations against the arguments after the call. A native
test adapter must make the corresponding assertions.

Use a mode directly on an input when the permission covers the whole value.
The same syntax works in a method signature.

| Input | Meaning | Python | Rust | C++ |
| --- | --- | --- | --- | --- |
| `Borrow player: Player` | Preserve the caller's value | `Player` | `&Player` | `const Player&` |
| `Mutate player: Player` | Allow in-place changes | `Player` | `&mut Player` | `Player&` |
| `Take player: Player` | Transfer ownership to the callee | `Player` | `Player` | `Player` |

The C++ translation takes an owned value by value. A caller can move into
it. Python callers agree to stop using a transferred object. Python itself
does not invalidate aliases.

Using any mode, `Modifies`, or `Effects` opts the function into an explicit
contract. Remaining inputs are borrowed, except that a `Modifies` path
infers `Mutate` on its input. An explicit `Mutate` with paths grants only
those paths. Existing unmarked functions retain their prior semantics.
`Pure` functions preserve all inputs, cannot take ownership or declare side
effects, and cannot use mutable globals or user I/O.

Inspect a type mapping with the CLI.

```sh
python3 -B promptc.py type 'Borrow Player'
python3 -B promptc.py type 'Mutate List[int32]' --target rust
python3 -B promptc.py type 'Take Buffer[float32]' --target cpp
```

## Describe external effects

```text
Public Variant SaveError:
  PermissionDenied: Path
  OutOfSpace: Path

Public Function save_game:
  Inputs:
    Borrow state: Buffer[uint8]
    destination: Path
  Effects:
    Write destination
  Returns: Result[none, SaveError]
  Behavior:
    Save the supplied bytes at the destination. Preserve the previous
    save if the write fails.
```

`Path` uses a JSON string in examples. Use `Read source` and
`Write destination` for named file inputs, and `Read input` and
`Write output` for the console. A bare `Read` or `Write` covers the whole
category. Additional English effect descriptions travel with the AST.
Place `Effects` and `Modifies` between `Inputs` and `Behavior`, on either
side of `Returns`. Each accepts indented entries or a single comma-separated
line.

The type checker resolves the mutation paths. Python source checks flag
common direct writes, simple aliases, known mutating calls, use after a
transfer, and common undeclared console and file operations. The example
runner snapshots protected parts of arguments before execution and
compares them afterward. Dynamic calls, aliasing through arbitrary helpers,
control flow and custom effects still need tests. The checks cannot prove
ownership safety or prevent I/O. Native targets receive the contracts
and mapped parameter types as generation guidance.

## Use a shared interface

```text
Module: library

Public Trait Store[Key, Value]:
  Behavior:
    Associate each key with its most recent value.
  Methods:
    put(Borrow key: Key, Take value: Value) -> none
    Pure find(key: Key) -> Optional[Value]

Public Class Table[Element]:
  Implements: Store[text, List[Element]]
  Methods:
    put(Borrow key: text, Take value: List[Element]) -> none
    Pure find(key: text) -> Optional[List[Element]]
```

Declare one or more traits on the `Implements` line before `Fields` or
`Methods`. Separate applications with commas. The checker resolves
generic arguments and compares each required method by input name, order,
type, ownership and result type. A required pure method must stay pure.
A class can supply extra methods.

Traits have the same visibility, imports and explicit re-exports as other
types. For example, `Uses: storage` lets a class implement
`storage.Store[text, integer]` when the dependency exports `Store`.
A trait can also be a parameter type. Use concrete classes for executable
JSON fixtures that construct an instance.

Python represents a trait with a protocol class, Rust with a trait, and
C++ with a concept or interface class. The source checks look for the
declared Python methods or native interface name. Native type checking
remains the target compiler's responsibility.
