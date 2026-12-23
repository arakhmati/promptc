# Review a change before generating code

Run these commands from a Git checkout. The first compares the working
tree against a commit, including staged, unstaged and untracked prompts.
The second shows which concrete implementations need work based on
their current locks. Neither runs a model or changes a file.

```sh
promptc diff main
promptc plan src/tidelock.prompt --instance all
```

Use `--json` for machine-readable output. With no revision, `diff` uses
HEAD. A change to a public signature includes the affected fields,
before and after declarations and a flag for potential breakage. Review
that flag with the consumer in mind. For example, adding an optional
field can be compatible for some targets. Text in Behavior stays English,
so wording edits count as behavior changes.

| Edit | Typical action |
| --- | --- |
| Add an example to a function | Retest the module |
| Update only Complexity | Refresh metadata |
| Change the behavior of one identifiable function | Regenerate that function and test its module |
| Change a private constant | Regenerate the module and retest or relink callers |
| Change a public signature | Regenerate the module and affected direct callers |
| Change a target strategy | Regenerate the affected implementation |

## Keep unrelated source intact

The `functions` table in each format 6 lock records separate hashes of
the signature, behavior, examples, effective strategy, combined contract
and implementation for each declared function. The enclosing lock pins
the entire prompt, source file and optional header. Use Git history to
retrieve the actual bytes.

```sh
promptc generate src/battle.prompt --instance python --model MODEL
promptc verify src/battle.prompt --instance python
```

For an isolated behavior edit, the plan lists the affected functions.
The driver sends the prior source and the selected names to the model.
It copies only those definitions into the old file, validates the merged
candidate and runs the module's examples before publishing. A downstream
failure during sync restores the previous files. Edited, unsnapshotted
sources, changed interfaces, strategies or ambiguous definitions can
require a full module regeneration. Check the plan before running it.

Scoped JavaScript edits support unambiguous top-level functions with
simple parameters, including named exports. The driver preserves the
signature and replaces only the body. Ambiguous syntax such as a regular
expression or interpolated template can require regenerating the module.

You can explicitly select a function and an existing implementation helper.
This example targets the Python helper that computes paths to a rally.

```sh
promptc regenerate src/battle.prompt --instance python --function advance --helper _route --model MODEL
```

Use `--fixture candidate.py` in place of the model for an offline
response. The same source extraction and checks apply. Only existing
helpers can be named. For a new helper, new import or signature change,
regenerate the whole module or use `accept-authored`.

Python uses top-level AST positions, including decorators. Rust and C++
use balanced braces after masking comments and literals. A native edit
replaces the body and retains the existing signature and header. If a
definition cannot be uniquely located, its lock uses `scope: file`.
Explicit scoped edits reject ambiguous names. The native scanner is
conservative and cannot parse every macro or overloaded template.

## Update saved review files

For a prompt edit in this repository, refresh the JSON review copy and
verify prompt coverage and snapshots from the root.

```sh
promptc ast src/battle.prompt > src/battle.ast.json
python3 -B check_all.py --source-only
git diff
```
