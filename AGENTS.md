# Maintain the prompts with the code

Every source file, test and script needs a corresponding `.prompt` file.
Start with the specification and update it with the implementation.
Describe the intended behavior in English and include concrete examples.
Implementation helpers can stay private.

- A module in `src/` or `stl/` can have one implementation per instance.
  Its lock names the source prompt and the output. Give each private
  module its own prompt and lock, including assembly and CUDA.
- Each generated binding wrapper has a prompt in `bindings/` selected
  by the caller in the instance TOML.
- Mirror every other source path in `specs/`, keeping the full extension.
  For example, `src/energy_test.cpp` has `specs/src/energy_test.cpp.prompt`.
  Use a `Test`, `Script`, `Header` or `Asset` declaration with the exact
  workspace-relative path, a Behavior section and Given/Expect examples.
  This includes the driver, scripts, test adapters and split headers.

Use `python3 -B check_all.py --list-sources` to inspect the mappings and
`python3 -B check_all.py --source-only` to check coverage, ASTs and locks
without a native build. Keep source-only snapshots labeled as such.
