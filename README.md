# promptc

Write a module's public interface and describe its behavior in English. Put small,
executable examples next to the functions they illustrate. Keep the accepted
implementation alongside the specification so a checkout works offline.

**promptc** is a prototype compiler driver for `.prompt` files. It parses
declarations and examples into JSON, supports explicit generation with a local
LLM, and checks a candidate before accepting it. Each Python prompt maps to
one Python module with the same stem. A model can introduce private helpers.

## Run the examples

Use Python 3.10 or later. The checked-in snapshots use only the standard library.
Run these commands from the repository root.

```sh
python promptc.py test examples/quine_mccluskey/quine_mccluskey.prompt
python examples/quine_mccluskey/quine_mccluskey.py 3 --ones 1 3 7 --dc 5 --details
python promptc.py test examples/2048/2048.prompt
python -m unittest -v test_promptc
```

For the Boolean function above, allowing row 5 fills the only missing odd row.
The output is `C`, the least significant bit. To launch the existing graphical
2048 example, run `python examples/2048/2048.py` on a desktop with Tkinter.
Its example tests run without a display.

| Example | Source | Parsed AST | Accepted Python | Checks |
| --- | --- | --- | --- | --- |
| Quine–McCluskey | [prompt](examples/quine_mccluskey/quine_mccluskey.prompt) | [JSON](examples/quine_mccluskey/quine_mccluskey.ast.json) | [module](examples/quine_mccluskey/quine_mccluskey.py) | 11 embedded examples and an independent enumeration of 7,171 cases |
| 2048 | [prompt](examples/2048/2048.prompt) | [JSON](examples/2048/2048.ast.json) | [module](examples/2048/2048.py) | 12 embedded examples and a headless rules suite |
| ECS | [prompt](examples/relay/ecs.prompt) | [JSON](examples/relay/ecs.ast.json) | [module](examples/relay/ecs.py) | 7 examples and 5 engine tests |
| Relay | [prompt](examples/relay/relay.prompt) | [JSON](examples/relay/relay.ast.json) | [module](examples/relay/relay.py) | 12 examples and 3 game tests |

## Relay and the entity-component system

[Relay](examples/relay/relay.prompt) is a six-room puzzle built on a reusable
[entity-component system](examples/relay/ecs.prompt). Start the game from the
repository root with Python 3.10 or later.

```sh
python promptc.py verify examples/relay/relay.prompt
python examples/relay/relay.py
```

The second command writes `relay.html` in the current directory and opens it.
Use `python examples/relay/relay.py --export relay.html` to save a standalone
copy for a phone or another machine. It plays offline.

Move with the arrows, WASD or swipes. Amber follows the controls. Blue mirrors
horizontal moves. Dock both at once. A wall lets one courier wait while the
other moves. A courier on a green switch opens the gate for the next turn.
Use **H** to see one optimal move, **Z** to undo and **R** to restart.

### From one prompt to two

An optional `Uses` line after the language names sibling modules. For example,
the game starts with

```text
Language: Python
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

The Python module explores every reachable position using that same turn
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
`<name>.prompt`. All commands except `ast` verify dependencies recursively.
The driver rejects cycles and stages verified modules alongside a candidate.
Generation provides the model with the dependency ASTs. Each module's
lock pins the hashes of its direct dependencies' lock files. Changing a
dependency invalidates downstream snapshots, even after the dependency
itself has been accepted again.

After editing the engine and its implementation, review and accept the
engine first, then recheck the game against the new engine.

```sh
python promptc.py accept-authored examples/relay/ecs.prompt
python promptc.py accept-authored examples/relay/relay.prompt
python promptc.py verify examples/relay/relay.prompt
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

A complete small program can fit in a single file such as `total.prompt`.

```text
Language: Python

Struct Summary:
  count: integer
  total: integer

Pure Function summarize:
  Inputs:
    values: tuple of integers
  Returns: Summary
  Behavior:
    Return the number of values and their sum.
  Examples:
    Given:
      values: []
    Expect:
      count: 0
      total: 0

    Given:
      values: [2, -1, 5]
    Expect:
      total: 6
```

The second example only cares about the total. Both examples are part of the
function's syntax tree. To see a real function and its examples, run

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
false positives. A passing build does not prove purity.

### Reading the grammar

- Use two spaces per level. Start with `Language`, optionally list
  modules with `Uses`, then declare structs and
  functions. The parser keeps field types, return descriptions and English
  behavior as strings. The Python target is implemented. Rust declarations can
  be inspected with `ast` only.
- `Examples` is optional. Each example has a `Given` and an `Expect`. Values use
  one-line JSON, including quoted strings, arrays, objects, booleans and null.
  Expectations compare data directly. There is no expression evaluation.
- Supply input arguments by name. For a single struct input, write its fields
  directly or nest them under the argument name. The runner builds nested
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
| `ast` | Parse the source and print JSON. Add `--function NAME` to focus on one declaration. |
| `test` | Check the current Python interface, run embedded examples, then run an optional external suite. No lock is needed. |
| `verify` or `build` | Compare source, output, compiler and test hashes with the accepted lock and check the interface. These operations run offline without executing the program. |
| `regenerate` | Produce a candidate using a local model or a saved response. Run the example and external checks before replacing the implementation and lock. |
| `accept-authored` | Bootstrap a Codex-authored module from its existing Python file after running the same checks. |

Each command accepts a prompt path. It is optional when the current directory
has a single prompt. For external tests the driver looks for `<stem>.rules.py`
beside the source and falls back to `rules.py`. It passes the candidate's path
as the first script argument. Example checks work independently of those files.

### Regenerate explicitly

Start Ollama locally and replace MODEL with an installed model name, or supply
a saved raw Python response. No model is required to inspect or test the examples.

```sh
python promptc.py regenerate total.prompt --model MODEL
python promptc.py regenerate total.prompt --fixture response.py
```

Generation sends the parsed tree to the local Ollama generate endpoint.
Candidate tests run Python in a subprocess under your account. The subprocess
does not sandbox untrusted code. Use trusted inputs and one writer at a time.

### Keep an accepted compilation in Git

Commit the prompt, corresponding Python module and lock together. Also retain
the driver and any external tests because their bytes are part of the snapshot.
The included `.gitattributes` keeps line endings consistent. The model may
produce different code on a future generation. Checkout restores the chosen bytes.
If interrupted between the two file replacements, `verify` detects a mismatch.

The adjacent `.ast.json` files are exported examples for reading and review.
Refresh one after editing its prompt with the following command in a UTF-8 shell.

```sh
python promptc.py ast examples/quine_mccluskey/quine_mccluskey.prompt > examples/quine_mccluskey/quine_mccluskey.ast.json
```

The shipped snapshots were authored by Codex and accepted offline.
The language checks the structure of declarations. The LLM interprets behavior,
so examples and independent tests matter.

## Boolean minimization

The solver orders covers by term count, total literals and then the sorted mask
tuple. It finds useful primes by tabulation and uses a memoized exact search
for the residual chart. The search may grow exponentially on large functions.
See E. J. McCluskey Jr., [Minimization of Boolean Functions](https://fab.cba.mit.edu/classes/862.22/notes/computation/McCluskey-1956.pdf)
(1956) for the algorithm and the first two criteria.
