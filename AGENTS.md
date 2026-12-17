# Maintain the prompts with the code

Every source file, test and script needs its own distinct `.prompt` file.
Start with the specification and update it with the implementation.
Describe the intended behavior in English and include concrete examples.
Implementation helpers can stay private.

Begin every module-level class, trait, variant, function, constant and variable
with exactly one of `Public`, `Internal` or `Private`. Write visibility
before `Pure`. Use `Internal` only in a named package. Implementation
prompts select functions already declared in the module.

Configuration files can use any format and need no prompt. Keep instance
selection and links in the existing TOML. For configuration that uses a
source extension, list its exact path in `workspace.configuration_files`
so the coverage check can distinguish it from a program or test.

- A module in `src/` or `stl/` can have one implementation per instance.
  Use the shared module prompt for the contract. Give each implementation
  a separate `Source` prompt in `specs/generated/` mirroring the exact
  file path. Its lock pins both prompts and the output. Give each private
  module its own prompt and lock, including assembly and CUDA.
- Each generated binding wrapper has a prompt in `bindings/` selected
  by the caller in the instance TOML.
- Mirror every other source path in `specs/`, keeping the full extension.
  For example, `src/energy_test.cpp` has `specs/src/energy_test.cpp.prompt`.
  Use a `Test`, `Script`, `Header` or `Asset` declaration with the exact
  workspace-relative path, a Behavior section and Given/Expect examples.
  This includes the driver, tests, adapters, split headers, HTML and
  JavaScript and WGSL. Keep JavaScript in its own file and inline it only on export.
- Put optional `Implementation`, `Tests` and `Benchmark` specifications
  alongside the module in `src/` or `stl/`. Keep the selected language,
  architecture and binding graph in the instance TOML.

Use `python3 -B check_all.py --list-sources` to inspect the mappings and
`python3 -B check_all.py --source-only` to check coverage, ASTs and locks
without a native build. Keep source-only snapshots labeled as such.
