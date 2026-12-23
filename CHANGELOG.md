# Changelog

## 0.2.0

- Run `promptc coverage` from an installed CLI to check source-to-prompt
  mappings in an existing repository. Use `--json` for portable paths
  and `workspace.exclude_directories` for exact vendor directories.
- Compare scalar and tensor observations in application contracts with
  `allclose`, explicit tolerances and indexed failure reports. The shape
  must match. Ordinary JSON expectations retain exact comparisons.

## 0.1.0

The first public release of PromptC includes the Python CLI and a set
of working projects.

- Write typed English contracts with visibility, effects and concrete examples.
- Review generated or authored source alongside its prompts, ASTs and
  dependency locks. Plan which functions need changes after an edit.
- Run the same examples in Python, Rust and C++ and connect native
  implementations to Python through pybind11.
- Audit formulas, scenarios, performance budgets and reproducible builds.
- Compare a wildfire forecast against a reference and measure its latency.
  Explore browser exports and WebAssembly with Tidelock.

Use the [quickstart](README.md#five-minute-quickstart) for a dependency-free
Python example. The [guide](docs/guide.md) covers optional toolchains.
