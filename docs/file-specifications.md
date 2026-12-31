# Checking file specifications

An ordinary file prompt describes one implementation. Keep its full path
and extension under `specs/` and append `.prompt`. Start with `Script:`,
`Test:`, `Header:`, `Source:` (generated output) or `Asset:`, then give
the workspace-relative source path. Write this file before changing code.

## What does the prompt cover?

```sh
promptc coverage
promptc coverage --semantic --json
promptc coverage --semantic --strict
```

All three check the inventory first. Plain `coverage --json` still returns
the 0.2 source-to-prompt mapping. Semantic review reads Python syntax without
importing project modules. For each public function, class and method it
looks for evidence in resolved behavior, declarations and examples.

| Category | Meaning | Example action |
| --- | --- | --- |
| deterministic | A name is absent from the inspected evidence | Document the parameter and its units |
| heuristic | A syntax pattern lacks an associated keyword or example | Check the rounding rule or add a boundary case |
| unsupported | No applicable analysis, for example C++, bindings or invalid Python | Review manually and use the language's own tooling |

Given `def rate(amount): return amount / 2`, a prompt saying only
“Return a number” can miss both identifiers and the calculation. Write
“The rate function returns amount divided by two” and give an example
with `amount: 6` and `result: 3`. For multiple symbols, keep their names
and behavior in the same paragraph. Guards, exceptions, assertions,
arithmetic and value returns supply cues for review. A shared term may
match the wrong function. A synonym may go unrecognized. Static analysis
cannot establish semantic equivalence or prove that a test is sufficient.

The JSON report contains `passed`, `counts`, `files` and `diagnostics`.
Each diagnostic gives a source, one-based line, prompt, category, code,
message and, where available, symbol. Findings are advisory unless
`--strict` is supplied. Strict mode fails on deterministic or heuristic
findings. Unsupported analysis remains visible and does not fail this gate.

## Execute a file example

In this repository, inspect [the formula prompt](../specs/promptc_formulas.py.prompt).
Its existing descriptive `Examples:` remain readable and are counted as
skipped. A separate block explicitly selects a scenario by name.

```text
  Run: rounding
    Given:
      value: -2.5
    Expect:
      result: -2
```

The [workspace manifest](../promptc.toml) authorizes the command.

```toml
[examples.adapters]
rounding = ["{python}", "-B", "example_adapter.py"]
```

Run `promptc examples --all` or `promptc examples --all path/to/project --json`.
The [adapter](../example_adapter.py) runs once per pair from the workspace
root with a 120-second timeout. Each argument is passed directly without
shell interpolation. An argument equal to `{python}` selects the active
interpreter. This scenario receives the following JSON on stdin.

```json
{"kind":"scenario","name":"rounding","given":{"value":-2.5}}
```

Write one finite JSON object to stdout, e.g. `{"value":-2.5,"result":-2}`.
Diagnostics belong on stderr. The adapter receives no Expect fields.
PromptC treats prompt values as data. Only run examples in a trusted
workspace after reviewing its manifest and adapter. They run with your
permissions, and an unsafe adapter can still execute arbitrary code.

Use simple Given keys and dotted Expect paths such as `items.0.price`.
Specify each value as JSON. Plain objects and lists compare exactly at
the selected path. True and 1 differ. Use
`{"allclose":[1,2],"atol":1e-6,"rtol":1e-5}` to require matching shape
and inclusive numeric [tolerances](application-contracts.md#compare-floating-point-results).
A missing path fails even if null is expected.

The report counts passed, failed, skipped and unsupported examples.
An unconfigured Run is unsupported and fails the command, as does a
mismatch or adapter failure. Rows include the owning prompt, example
origin (`source`), implementation, name, one-based example number, status
and failures. Correct the indicated case and rerun. Descriptive-only
projects can succeed with zero executed examples. Check the passed count
when CI requires a particular example.

## Share a rule across files

Both [contract parsing](../specs/promptc_contracts.py.prompt) and
[auditing](../specs/promptc_audit.py.prompt) import
[comparison.section.prompt](../specs/comparison.section.prompt).
Here is an excerpt from the shared file.

```text
Section: comparison
  Type: NumericTensor
    A finite JSON number or a nonempty rectangular array of such numbers.
  Formula: error_limit
    Expression: atol + rtol * abs(expected)
  Invariant: inclusive
    Accept an element exactly at error_limit. Reject any larger error.
```

A consumer can use that formula to check an independently observed error.
This reduced version illustrates the file grammar.

```text
Script: promptc_audit.py
  Import: comparison.section.prompt
  Behavior:
    Compare absolute error against error_limit including the boundary.
  Run: limit
    Given:
      actual: -7
      expected: -10
      atol: 0.5
      rtol: 0.25
    Expect:
      result: {"formula":"error_limit","inputs":{"atol":"atol","rtol":"rtol","expected":"expected"}}
      accepted: true
```

The configured limit adapter measures the absolute error and calls the
real comparison function. The formula binds its variables to returned
fields. The error is 3 and the budget is 0.5 + 0.25 × 10 = 3. A second
case checks that an error of 3.01 fails the comparison.

Write declarations in this order.

1. File header or `Section: name` followed by zero or more `Import:` lines.
   Use relative paths or `workspace:specs/comparison.section.prompt` for
   consumers in different folders. Imports must end in `.section.prompt`.
2. Named `Type`, `Formula`, `Invariant`, `Requirement` or `Constraint`
   blocks with four-space bodies. Use simple identifier names. Only
   Formula has executable semantics, through the existing restricted
   arithmetic grammar. The other blocks contribute prose to the resolved
   behavior, without creating runtime validators or changing typed modules.
3. Local `Behavior:` and at least one example in `Examples:` or `Run: name`.
   A section may contain definitions or example groups alone. Repeat
   Given/Expect pairs inside one Run to exercise different inputs.

Inspect `promptc ast specs/promptc_audit.py.prompt` to see origins and
transitive dependencies. Resolution visits the local prompt first and
then imports depth first in written order. A common child appears once
per consumer. A shared Run executes for each importing file. Duplicate
definition names or repeated Run names in one expansion fail. Imports
reject cycles, missing files, symlinks and traversal. Application contracts
continue to import contracts, and typed modules retain `Uses`.

## Review Git drift in CI

```sh
promptc drift --since main
promptc drift --since HEAD --json
```

Fetch the base commit before a shallow CI checkout compares against it.
The target is the current working tree, including staged, unstaged and new
sources. For example, change `return amount / 2` to `return amount / 3`
in an isolated checkout and compare against HEAD. Expect an
`unreviewed-source` failure, calculation and constant diagnostics, and a
possible stale example. Update the prompt and its expected result to 2.
Rerun drift and examples. The gate clears when the mirror or a resolved
section changes. Review hints can remain because the calculation changed.

Changing a shared section reports each dependent source even if its code
is unchanged. For Python, drift compares syntax for interfaces, arithmetic,
literals, guards and exceptions. It flags possible references to removed
names and unchanged examples. Other languages retain file-level checks.
The command fails for invalid inventories or revisions and unreviewed
sources. A simultaneous unrelated prompt edit can clear that gate.
Inspect the diff and run actual examples before accepting it.

For an executable comparison with a saved application, continue to use
`promptc drift contracts/payments.prompt` with the optional archive and
digest described in [application contracts](application-contracts.md).
