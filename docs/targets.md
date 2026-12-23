# Language targets

Keep the module and its examples in English. Choose an implementation language
in the instance. For example, [Tidelock's JavaScript instance](../generated/tidelock/javascript/instance.toml)
selects `javascript` for both [battle](../src/battle.prompt) and
[tidelock](../src/tidelock.prompt). Each source has its own implementation
prompt and lock under the same project and instance.

From the repository root, inspect the profiles or try the JavaScript game.

```sh
python3 -B promptc.py targets
python3 -B promptc.py targets --target ts --json
python3 -B promptc.py type 'Map[text, List[integer]]' --target go
python3 -B promptc.py type 'Optional[Pair[integer, text]]' --target ts
python3 -B promptc.py verify src/battle.prompt --target js
python3 -B promptc.py test src/battle.prompt --target js
printf '0 0\n' | python3 -B promptc.py run src/tidelock.prompt --target js
```

The two type queries print `Go map[string][]int64` and
`TypeScript [number, string] | null`. Spellings guide generation.
The portable type checker still owns element types, ranges and shapes.
A target without a direct equivalent can retain a portable type name.
For example, JavaScript uses numbers for integer examples and needs an
explicit encoding for integers beyond its safe range.

## Adding an implementation

Run `promptc add-target src/calculator.prompt --target ts` in a workspace
containing a calculator project. This creates the TypeScript instance
and one source specification for each public module in that project.
It refuses to overwrite an existing instance. Review the new specifications
and use `promptc generate src/calculator.prompt --target ts --model MODEL`
or supply an implementation with `--fixture`. Select the canonical slug
in the instance TOML and reuse the original module examples.

## Choosing a toolchain

Use a slug, display name or alias on the command line. Use the canonical
slug for configuration tables and language-specific prompts. The table
shows the default single-module workflow. Check `targets --json` for
exact argument lists. Availability means that the command name occurs
on PATH. Version, platform, dependencies and project configuration are
checked by the actual tool when it runs.

| Target | Suffix | Default check or build | Execution and limits |
| --- | --- | --- | --- |
| Python (`py`) | .py | Dedicated Python checks | Python driver and example runner |
| Rust (`rs`) | .rs | Rust compiler | Dedicated native driver and test clients |
| C++ (`cpp`, `cxx`) | .cpp, .hpp | C++ compiler | Dedicated native driver, split files and binding support |
| C | .c | `cc` produces an object | Set `protocol = "json"` for an executable, or supply custom commands. Private C ABI modules keep their existing driver |
| Assembly (`asm`) | .S | Native object tools | Private C ABI modules |
| CUDA (`cu`) | .cu | `nvcc` | Private C ABI modules |
| JavaScript (`js`, `mjs`) | .js | `node --check` | Node runs ES modules and examples |
| TypeScript (`ts`) | .ts | `tsc` 5+ emits ES2022 modules with bundler resolution | Same Node runner after compilation |
| Go (`golang`) | .go | `go build` on one file | Run a main package. Configure a package build for multiple Go files |
| Java | .java | `javac` | Run the unnamed-package class matching the file stem |
| C# (`csharp`, `cs`) | .cs | `csc` builds a library | Override the build and run commands for an executable or SDK project |
| Kotlin (`kt`) | .kt | `kotlinc` builds a JAR | `java -jar` needs a main function |
| Scala | .scala | `scalac` | Run the main object matching the file stem |
| Swift | .swift | `swiftc -typecheck` | `swift` interpreter |
| Dart | .dart | `dart analyze` | `dart` |
| Ruby (`rb`) | .rb | `ruby -c` | `ruby` |
| PHP | .php | `php -l` | `php` |
| Lua | .lua | `luac -p` | `lua` |
| Perl (`pl`) | .pl | `perl -c` | `perl` |
| R | .R | Parse with `Rscript` | `Rscript` |
| Julia (`jl`) | .jl | Parse with `julia` | `julia` |
| Zig | .zig | `zig ast-check` | `zig run` |
| Bash (`sh`, `shell`) | .sh | `bash -n` | `bash` |
| SQL | .sql | `sqlfluff parse` using SQLite syntax | Choose a database and test runner explicitly |
| HTML (`htm`) | .html | `html-validate` | See [browser engines](web-engines.md) for application bundles |
| CSS | .css | `stylelint` | Supply the lint configuration required by the project |
| WGSL | .wgsl | `naga` | Choose a GPU host explicitly |
| WebAssembly (`wat`, `wasm`) | .wat | `wat2wasm` emits .wasm | Choose a runtime appropriate to the imports |

A language profile selects tools. A mixed-language project still needs
a supported binding for every call across language boundaries.

## What gets checked

`snapshot` records source-only work. `verify` checks the saved inputs,
implementation and settings without executing configured commands.
For command profiles the offline check looks for declared names in source
text. HTML and CSS only need nonempty source. JavaScript and TypeScript
use named ES exports, with one declaration per export or an explicit
export list. The offline check cannot prove signatures, visibility or
effects in arbitrary languages. Use a compiler and contract tests for
those guarantees.

`build` runs the configured checker or compiler. `run` builds first and
needs a runnable artifact. `test` checks examples. A module that declares
examples needs an actual runner before its implementation can be accepted
as tested. With no examples, the toolchain check can run alone.
Structured `.test.prompt` suites on the new profiles require the built-in
Node runner or a program that implements the JSON protocol.

### ES module examples

Node imports the staged module and its siblings under a local
`package.json` with `"type": "module"`. Use named exports and relative
imports ending in `.js`. Keep helpers local. Export `main` if declared.
The run command calls it once after import. A module with its own CLI
entry should guard direct invocation, as in
[tidelock.js](../generated/tidelock/javascript/tidelock.js).

The built-in runner awaits functions, uses positional arguments in
declaration order, and handles defaults, single-record inputs, partial
results, `after.` expectations and class call sequences. Each class example
starts with an empty constructor. Use plain JSON objects and arrays.
The runner detects changes to borrowed arguments and blocks common console
operations during pure calls. These checks cover the exercised examples.
Use an explicit runner for specialized types, private examples or
additional effect checks.

### Programs that speak JSON

A program with a command-line entry point can opt into the JSON protocol.
For example, in `generated/calculator/perl/instance.toml` write

```toml
[instance]
target = "perl"

[targets.perl]
protocol = "json"
```

Each example starts a fresh invocation of the run command. Read one JSON
request from standard input and write one response to standard output.
Send diagnostics to standard error. The driver compares the result with
the original example. A class example keeps its instance for all calls
in that request.

| Request | Response |
| --- | --- |
| `{"function":"twice","inputs":{"n":21}}` | `{"result":42}` |
| `{"function":"increment","inputs":{"n":21}}` | `{"result":null,"after":{"n":22}}` |
| `{"class":"Stack","calls":[["push",1],["pop"]]}` | `{"results":[null,1]}` |

### A project-specific test command

For a language-specific harness, replace the JSON protocol with a
`test` command. For a Perl module named `twice`, put the harness in
`src/twice_test.pl` with a corresponding `specs/src/twice_test.pl.prompt`.
The driver stages this file alongside the candidate.

```toml
[targets.perl]
test = ["perl", "{dir}/{stem}_test.pl", "{source}"]
```

The command receives the entire module AST on standard input, including
its examples. Check every function example and every class sequence.
Exit nonzero on failure. On success write a single JSON object such as
`{"passed":3}`. The count must match the module. Each class sequence
counts as one example. Use `{"passed":0}` after a successful custom suite
for a module without inline examples.

## Registering a language

Add a workspace-local table to `promptc.toml`. For example, a project
can use its own compiler for a language called Mosaic.

```toml
[languages.mosaic]
name = "Mosaic"
aliases = ["mos"]
extension = ".mos"
guidance = "Use the standard collection types."
check = ["mosaic", "check", "{source}"]
build = ["mosaic", "compile", "{source}", "-o", "{output}"]
output = "{stem}.bin"
run = ["{output}"]
protocol = "json"

[languages.mosaic.types]
integer = "Int"
text = "String"
List = "Vector<{0}>"
Map = "Dictionary<{0}, {1}>"
```

Select `target = "mosaic"` in the instance. Override commands, guidance,
capabilities, protocol and type spellings in `[targets.mosaic]` when a
particular instance needs different settings. A workspace can also
override the command defaults of an existing language with its canonical
`[languages.<slug>]` table. Dedicated drivers keep their own options.

Each command is an argument list. The driver substitutes absolute paths
for `{workspace}`, `{dir}`, `{source}` and `{output}`. The `{stem}`
placeholder is the module filename without its extension. The default
output is the staged source. Compiled outputs use a local filename.
A type template refers to its arguments by zero-based index. Double
literal braces in templates and command arguments.

Commands run directly in the staging directory with a 120-second timeout.
There is no implicit shell expansion. Compilers, interpreters, generated
code and test programs run with the invoking user's privileges. Review
workspace commands and candidate code before running them.
