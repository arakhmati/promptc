# PromptC 0.3

Define a function in English, give it typed inputs and executable examples,
then check its implementation against that contract. Write the code by hand
or generate it with a local model. PromptC records hashes of the prompt
and source alongside build settings in lock files. Reviewers can see what
changed and which implementations need work.

For example, this excerpt from [`similarity.prompt`](src/similarity.prompt)
defines a calculation shared by the [Python](generated/similarity/python/similarity.py),
[Rust](generated/similarity/rust/similarity.rs) and
[C++](generated/similarity/cpp/similarity.cpp) implementations.

```text
Public Pure Function squared_distance:
  Inputs:
    left: List[integer]
    right: List[integer]
  Returns: integer
  Behavior:
    Find the squared Euclidean distance between two vectors of equal length.
    Use vectors.dot to take the dot product of each vector with itself.
    From their sum subtract twice the dot product of left with right.
  Examples:
    Given:
      left: [1, 2]
      right: [4, 6]
    Expect:
      result: 25
```

## Five-minute quickstart

From the repository root, use Python 3.12 or newer and a POSIX shell.
The Python implementation is included. You can run it without a model,
native compiler or GPU.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
promptc --version
promptc check src/similarity.prompt
promptc verify src/similarity.prompt --instance python
promptc test src/similarity.prompt --instance python
promptc build src/similarity.prompt --instance python
python build/similarity/python/similarity.py 1,2 4,6
```

Expect `promptc 0.3.0`, three passing examples and a final output of **`25`**.
The two coordinates differ by 3 and 4, so the squared distance is 3² + 4² = 25.

`check` validates the contract. `verify` checks the saved files against
their locks. `test` executes the examples. Run
`promptc plan src/similarity.prompt --instance python` to see why both
`vectors` and `similarity` can be reused in a fresh checkout.

## Use PromptC in an existing project

You can keep your current build and test tools. Describe source files
in mirrored prompts such as `specs/src/layers.py.prompt`, then run
`promptc coverage` from the project root. It checks the mapping without
executing your project. Add an [application contract](docs/application-contracts.md)
to test real outputs, including [numeric arrays](docs/application-contracts.md#compare-floating-point-results).
See the [coverage guide](docs/guide.md#check-an-existing-workspace) for setup.

### Review and exercise file specifications

Run these from this checkout. For drift, choose a commit you have locally.

```sh
promptc coverage --semantic --json
promptc examples --all
promptc drift --since HEAD
promptc ast specs/promptc_audit.py.prompt
```

The first command checks Python identifiers and suggests gaps in behavior
and examples. The second runs four checks of rounding and numeric tolerances.
The third reviews edits since the chosen commit. The AST shows how the
[shared comparison rules](specs/comparison.section.prompt) reach the audit
prompt. See the [file specification guide](docs/file-specifications.md) for
the adapter protocol, exit statuses and limits of static analysis.

## Measure performance

[Emberline’s benchmark](src/wildfire.bench.prompt) measures one fire
forecast on a seeded 128 × 128 grid. In the same environment, install
NumPy for the tiled implementation and run the comparison and benchmark.

```sh
python -m pip install numpy
promptc compare src/wildfire.prompt --instance python
promptc benchmark src/wildfire.prompt --instance python
```

The comparison checks 49 cases against an independent reference.
The benchmark discards three warmups and measures 15 calls. It requires
a median of at most 10 ms and at least 100 calls per second. Inspect
`build/emberline/python/wildfire.bench.json` for the median, p95 and
pass status. [Explore six configurations](docs/guide.md#compare-benchmark-and-tune)
or inspect a [recorded run](benchmarks/emberline-python.json). Results
depend on hardware and system load.

## Explore the project

| Goal | Start here |
| --- | --- |
| Create a project or add a dependency | [Projects and packages](docs/packages.md) |
| Write a contract and review its implementation | [PromptC guide](docs/guide.md) · [Ownership and effects](docs/ownership.md) |
| Review changes and regenerate selected functions | [Change planning](docs/changes.md) |
| Check formulas, scenarios, timing and reproducible builds | [Application contracts](docs/application-contracts.md) |
| Choose a compiler or package a browser game | [Language profiles](docs/targets.md) · [Browser engines](docs/web-engines.md) |

Builds, tests and adapters can execute code with your account’s permissions.
Review unfamiliar projects and generated code before running them.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Apache 2.0 license](LICENSE)
