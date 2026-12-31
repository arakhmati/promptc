# Audit an application with PromptC 0.3

An application contract checks results across modules, saved state and
running processes. Keep the typed contracts and file specifications
alongside it.

## Try the payments example

Install the [PromptC CLI](../README.md#five-minute-quickstart). The following
example runs offline with Python 3.12. Run adapters and build commands
only from sources you trust. They run as your user. A temporary directory
isolates files but provides no security sandbox.

Start in an empty directory. Mark the workspace root and create a folder
for a shared formula.

```sh
printf '[workspace]\n' > promptc.toml
mkdir -p contracts/payments
```

Save this small application as `payments.py`. It calculates a payment
in whole cents and exports a sample rate table for incomes from 100 to
104 cents when run as a script.

```python
from pathlib import Path


def payment(income):
    return income // 4


if __name__ == "__main__":
    rows = (f"{n},{payment(n)}\n" for n in range(100, 105))
    Path("rates.csv").write_bytes("".join(rows).encode("ascii"))
```

Save the following adapter as `adapter.py`. It calls the application and
reports observations. PromptC calculates the expected values separately.

```python
import json
import sys
from time import perf_counter_ns

from payments import payment

request = json.load(sys.stdin)
given = request["given"]
income = given["income"]
if request["kind"] == "scenario":
    result = {"income": income, "paid": payment(income)}
else:
    samples = []
    total = 0
    for _ in range(given["batches"]):
        start = perf_counter_ns()
        total += sum(payment(income) for _ in range(given["batch_size"]))
        samples.append((perf_counter_ns() - start) / 1_000_000)
    result = {"samples_ms": samples, "total_paid": total}
print(json.dumps(result))
```

Save the rule in `contracts/payments/formulas.prompt`.

```text
Contract: formulas
  Formula: quarter
    Behavior:
      Pay one quarter of income, rounded down to whole cents.
    Expression: floor(income / 4)
    Given:
      income: 101
    Expect:
      result: 25
```

Save the application contract as `contracts/payments.prompt`. The recipe
pins the exact CSV bytes, including the final line feed.

```text
Contract: payments
  Import: payments/formulas.prompt
  Adapter: ["{python}","-B","adapter.py"]
  Scenario: payday
    Behavior:
      Pay the expected amount even when division leaves a remainder.
    Given:
      income: 101
    Expect:
      income: 101
      paid: {"formula":"quarter","inputs":{"income":"income"}}
  Performance: batch_payments
    Given:
      income: 101
      batches: 100
      batch_size: 100
    Expect:
      sample_count: 100
      total_paid: 250000
      p95_ms: 5
      total_ms: 100
  Rebuild:
    File: promptc.toml
    File: payments.py
    File: adapter.py
    File: contracts/payments.prompt
    File: contracts/payments/formulas.prompt
    Command: ["{python}","-B","payments.py"]
    Output: rates.csv 8d544e3d925f4954b0d250c1798ab3111f50529044d4d0a7e530c709cb05d0f1
```

Check the structure and run the cases from the project root.

```sh
promptc check contracts/payments.prompt
promptc ast contracts/payments.prompt
promptc formulas contracts/payments.prompt
promptc scenarios contracts/payments.prompt
promptc drift contracts/payments.prompt
promptc performance contracts/payments.prompt
promptc audit contracts/payments.prompt --json
```

| Action | What it checks |
| --- | --- |
| `check` and `ast` | Syntax, imports, input bindings and recipe structure. Neither command executes an adapter. |
| `formulas` | The expected numeric result of every formula example. |
| `scenarios` | Observations from the application against the selected expectations, including computed values. |
| `drift` | All formula and scenario checks. Add a trusted archive to compare even unasserted observations with a previous release. |
| `performance` | Timing distributions and functional results from each workload. |
| `pack` and `reconstruct` | Produce a portable reference or verify every declared build output in a fresh directory. |
| `audit` | All declared formulas, scenarios, budgets and artifact hashes together. |

Use `--json` on the execution commands for machine-readable reports.
A failed expectation identifies the prompt, case, example number, field,
expected value and observed value. Mismatches and execution errors exit
nonzero. A standalone scenario or drift run reports changed artifact hashes
separately and continues to check the new behavior. Both `audit` and
`reconstruct` require matching hashes. Only declared cases run. An English
paragraph or a file-level example alone cannot guarantee the program's behavior.

## Split a long prompt

Keep one mirrored prompt for each file. An `Import` line before `Behavior`
adds a section relative to the current file. For example, a source called
`ledger.js` can have the following `specs/ledger.js.prompt` file.

```text
Script: ledger.js
  Import: fees.section.prompt
  Behavior:
    Count deposits in whole coins.
  Examples:
    Given:
      deposits: [2,3]
    Expect:
      balance: 5
```

Give `specs/fees.section.prompt` its own behavior and examples.

```text
Section: fees
  Behavior:
    Deduct one coin for each withdrawal.
  Examples:
    Given:
      balance: 5
      withdrawal: 2
    Expect:
      balance: 2
```

The CLI expands local text first, then follows imports in written order,
depth first. A shared child contributes once. Sections can import more
sections. Relative imports stay below the importing folder. In a file
prompt or section, use `Import: workspace:specs/fees.section.prompt`
to share definitions across folders. See the [file grammar](file-specifications.md)
for typed descriptions, shared formulas and executable `Run` blocks.
Cycles, traversal, links,
missing files and unused sections fail validation. A changed section
invalidates dependent source and browser snapshots. The typed module
`Uses` syntax still controls code dependencies and visibility.

Use `promptc drift --since main` for a static Git review. The contract
command `promptc drift contracts/payments.prompt` below executes scenarios
and can compare the observations with a trusted archive.

## Write an executable case

Put application entry points and their imported modules under `contracts/`.
Start each file with `Contract: name`. Import other contract files by
relative path. Case names are unique across the graph. Each case accepts
an optional English Behavior paragraph and one or more Given/Expect pairs.

A scenario launches a process with an argument array. Use `{python}` for
the current interpreter. The working directory is the nearest workspace
with `promptc.toml`, otherwise the entry file's directory. A Rebuild
recipe changes the working directory to the newly built project.

The adapter reads one JSON object on stdin. For the `payday` scenario it
receives `{"kind":"scenario","name":"payday","given":{"income":101}}`.
Return one JSON object on stdout. Send diagnostics to stderr and exit
nonzero on errors. Never copy expectations into an adapter. PromptC runs
one process per example and checks the observations itself. Timeouts are
120 seconds per scenario and 480 seconds per performance case.

Use dotted paths such as `replies.2.accepted` for nested fields and array
indices. Missing keys fail even when the expected value is null. Ordinary
JSON values compare exactly, including nested containers. Booleans are
distinct from numbers. Formula bindings name observed fields. An optional
`"tolerance":1e-10` on the formula object permits an absolute difference.

The expression language permits numeric literals, named inputs,
parentheses, unary signs, `+ - * /`, `min`, `max`, `abs`, `sqrt`, `floor`,
`ceil` and `round`. Ties round toward positive infinity. Every intermediate
value must be finite and within ±9,007,199,254,740,991. Expressions have
limits of 2,048 ASCII characters, 128 syntax nodes and 32 levels.
No attribute access, imports, arbitrary calls or host evaluation are allowed.

## Measure performance

A `Performance` case has the same format as a scenario. Return
`samples_ms` as a nonempty list of finite, nonnegative durations. PromptC
calculates `sample_count`, `total_ms`, `mean_ms`, `max_ms` and nearest-rank
`p95_ms`. Declare at least one time limit in Expect. Limits are inclusive.
Check ordinary fields too, so doing less work cannot win the benchmark.

The payment workload checks 100 batches of 100 payments. It allows
100 ms in total and 5 ms at the 95th percentile. Every batch must run
to reach the expected total of 250,000 cents. The measured interval
excludes interpreter startup and JSON handling. Set budgets from
measurements on comparable, idle hardware and review budget changes
separately from code.

## Reconstruct and compare a release

The `Rebuild` recipe enumerates all inputs, one command and each
expected output with its SHA-256. File paths are workspace relative.
Include `promptc.toml` so nested contract files can locate the workspace
after restoration. Include each build input and every prompt you want to
preserve. Keep generated outputs, credentials and local state out of the
inputs. Review output pins. No command automatically accepts new hashes.

```sh
promptc pack contracts/payments.prompt --output build/payments.zip
promptc reconstruct contracts/payments.prompt
```

Record the printed archive digest independently. With the trusted contract
tree and PromptC installed, a second machine can restore the project without
the original application checkout. Set `PIN` to the trusted digest before running
the following command. The optional destination must be new.

```sh
promptc reconstruct contracts/payments.prompt --archive build/payments.zip --sha256 "$PIN" --output restored
```

The ZIP keeps the original prompts and adds one Asset prompt containing
the path, digest and base64 bytes of every other input. These snapshots
give exact reproducibility. Prose alone cannot recover the original
implementation bytes. PromptC rejects unsafe paths and duplicate, missing
or modified members. It uses the command in the trusted local contract.

To check an edit against a previous release, keep the same input layout
and run `promptc drift contracts/payments.prompt --archive build/payments.zip
--sha256 "$PIN"`. Both builds receive the current scenario inputs. A
changed observation outside the explicit expectations also fails the
comparison. Keep timestamps, timing samples and other nondeterministic
values out of scenario output.

## Compare floating-point results

Use an `allclose` expectation for a floating-point observation in a
scenario or performance case. For example, a classifier can report two
rows of probabilities.

```text
  Scenario: probabilities
    Given:
      inputs: [[0,0],[0,1]]
    Expect:
      output: {"allclose":[[0.5,0.5],[0.26894142,0.73105858]],"atol":1e-6,"rtol":1e-5}
```

For each element, PromptC checks
`abs(actual - expected) <= atol + rtol * abs(expected)`. Give at least
one finite nonnegative tolerance. The other defaults to zero. A scalar
or nonempty rectangular numeric array is required, with exactly matching
shape and no broadcasting. An error in the second row’s first value
appears as `output.1.0`. Use plain JSON for exact comparisons, including
shapes, counts and types. Drift against recorded observations remains exact.
