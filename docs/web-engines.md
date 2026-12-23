# Tidelock browser engines

Choose a browser instance to run a [Tidelock](tidelock.md) match entirely
in a browser. All four choices use the same HTML, controls and optional
WebGPU overlay. The selected [battle module](../src/battle.prompt)
calculates moves, combat and influence. No simulation server is required.

| Instance | Engine | Tool needed to package the engine | What the browser loads |
| --- | --- | --- | --- |
| `web-javascript` | JavaScript | None beyond promptc | Embedded ES module |
| `web-rust` | Rust | `rustc` with `wasm32-unknown-unknown` | Embedded WebAssembly |
| `web-cpp` | C++20 | Zig C++ with `wasm32-wasi` | Embedded WebAssembly |
| `web-python` | Python | None beyond promptc | Embedded Python source and Pyodide 0.27.7 from a CDN by default |

## Build and play

Run these commands from the repository root with Python 3.11 or later.
Choose any one instance. The default HTML target is `web-javascript`.

```sh
python3 -B promptc.py build src/tidelock.prompt --target html
python3 -B promptc.py build src/tidelock.prompt --instance web-rust
python3 -B promptc.py build src/tidelock.prompt --instance web-cpp
python3 -B promptc.py build src/tidelock.prompt --instance web-python
```

Open the corresponding `build/tidelock/<instance>/index.html`.
JavaScript, Rust and C++ work offline from that file. Python needs
access to its runtime directory when the page starts. If a compiler or
runtime is unavailable, the build or page reports the failure. The
selected engine never silently changes.

For Rust, install the target with `rustup target add wasm32-unknown-unknown`.
Set `RUSTC` to choose a specific compiler. Rust 1.85.0 was tested.
For C++, install Zig 0.15.2 and put `zig` on the path or set `ZIG` to
its executable. Zig supplies the C++ frontend and WASI libraries.
The C++ build targets a WebAssembly reactor with no main function.

## Follow a call

Run `python3 -B promptc.py bindings src/tidelock.prompt --instance web-rust`
to inspect the links. The [Rust instance](../generated/tidelock/web-rust/instance.toml)
selects `battle` under `[bindings.javascript]`. Its wrapper prompt selects
[web/battle.rs](../web/battle.rs), which imports the original
[generated module](../generated/tidelock/rust/battle.rs). The
[C++ wrapper](../web/battle.cpp) links the selected implementation
through its header. The [Python wrapper](../web/battle.py) runs beside
the selected Python implementation in a Pyodide interpreter.

The UI awaits `globalThis.promptcEngine` once. Each engine then provides
two synchronous functions that return independent JavaScript arrays.

| Call | Result |
| --- | --- |
| `advance([], [], 0)` | A new 922-integer frame at tick zero |
| `advance(frame, [3, 24, 16], 1)` | A frame one tick later with all three rallies at column 24, row 16 |
| `compute_influence([[0, 1, 0]], [[1, 0, 0], [1, 2, 0]])` | `[[[0, 0, 0]], [[6, 3, 6]]]` |

The [loader](../web/runtime.js) passes Python arguments and results as JSON.
The two WebAssembly adapters exchange signed 32-bit words, sufficient for
Tidelock's bounded values. They widen words into the generated modules'
64-bit integers and flatten the output. The loader reads the buffer address
again after each call because resizing can move the result. These adapters
expect valid game frames and unit triples. WASI has no file access in this
page, and invalid C++ inputs that throw will trap at the browser boundary.

## Host Python locally

The [Python instance](../generated/tidelock/web-python/instance.toml)
uses `https://cdn.jsdelivr.net/pyodide/v0.27.7/full/`. To serve Python
without contacting the CDN, set its runtime directory to a location
you control. For example, to serve everything from loopback, set the
following in that instance.

```toml
[settings]
index_url = "./pyodide/"
```

Review the change, snapshot it, build, and place the matching Pyodide
distribution beside the page. The npm install downloads the distribution
during setup. The local server only serves static files.

```sh
python3 -B promptc.py snapshot src/tidelock.prompt --instance web-python
python3 -B promptc.py build src/tidelock.prompt --instance web-python
npm install --prefix build/python-runtime --no-save pyodide@0.27.7
cp -R build/python-runtime/node_modules/pyodide build/tidelock/web-python/
python3 -m http.server 8000 --bind 127.0.0.1 --directory build/tidelock/web-python
```

Open [the local page](http://127.0.0.1:8000/). A runtime served from a
different origin must allow cross-origin access.

## Verify the package and exercise the engines

```sh
python3 -B promptc.py verify src/tidelock.prompt --instance web-cpp
python3 -B -m unittest -v test_web_engines
```

The browser snapshot pins the source inputs and engine lock. Verification
checks those inputs without running WebAssembly or downloading Pyodide.
A build writes the HTML digest to `build.json` beside the page. Compiler
binaries and remotely served runtime files are outside the snapshot.

The adapter tests check diagnostics and the Python bridge. With Playwright
and Chromium installed, they also exercise actual engine calls in a
browser. Set `CHROMIUM` to the executable path and `PYODIDE_DIR` to a
local Pyodide distribution such as `build/python-runtime/node_modules/pyodide`.
The Python browser test serves those files through Playwright's request
interception. Tests for missing optional tools are skipped.
