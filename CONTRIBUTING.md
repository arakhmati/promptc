# Contributing to PromptC

Start with the [quickstart](README.md#five-minute-quickstart) and the
[repository conventions](AGENTS.md). A small change to an existing
example makes a good first contribution.

## Work from the contract

1. Describe the behavior and a concrete Given/Expect example in the
   affected prompts before editing source or tests. Include failure
   cases when a diagnostic changes.
2. Update the implementation and regression tests. Each script, test,
   binding and generated output has its own prompt. Find the file pairs
   with `python -B check_all.py --list-sources`.
3. Review the diff. If the contract, compiler or implementation changed,
   inspect the [change plan](docs/changes.md) and refresh the affected
   ASTs and locks. A source-only snapshot records hashes. It carries
   no evidence that the code ran.
4. Include the commands you ran and any skipped targets in the pull
   request. For performance work, also give the hardware, inputs,
   toolchain versions and before/after measurements.

## Run the checks

From the repository root in the quickstart environment, run the
source checks first. They require no native compiler or model.

```sh
python -B check_all.py --source-only
git diff --check
```

Review code and build settings before executing a checkout. For the
portable suite use Python 3.12, Node.js 22, Rust with edition 2024
support and a C++23 compiler. Install Python development headers for
the extension tests.

```sh
python -m pip install pybind11==3.0.4 numpy==2.3.5
python -B check_all.py
```

The suite exercises examples, bindings and equivalent Relay exports.
Some tests depend on additional tools. See the [guide](docs/guide.md)
for the GPU example and [browser engines](docs/web-engines.md) for
WebAssembly and browser prerequisites.

Keep local environments, model files, credentials and build products out
of commits. See the [security policy](SECURITY.md) for sensitive reports.
