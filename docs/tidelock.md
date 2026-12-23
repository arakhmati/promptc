# Tidelock

Kestrel and Ember are racing to secure three signal relays on a narrow
stretch of land. You command Kestrel's 150 teal skimmers in three squadrons.
The computer sends 50 red skimmers toward each relay. The first team to
450 points wins.

## Play a match

Run this from the repository root to open a browser with the Python engine.

```sh
python3 -B play_tidelock.py
```

To play without a server, export the game and open the resulting file in
a browser. The export includes the JavaScript simulation, chart, controls
and optional WebGPU shader. It needs no remote assets.

```sh
python3 -B play_tidelock.py --export Tidelock.html
```

1. Survey the map before starting. Select **Osprey** and tap **A**. Send
   **Harrier** and **Falcon** to **B**. You can also tap any walkable
   point on the map to stage a squadron near a crossing.
2. Choose **Start battle**. A filled ring secures a relay. Each relay earns
   its owner one point per tick, or five points per second at normal speed.
   Watch the opposing meter and reinforce a relay before you lose it.
3. Use **Influence** to see where each side is strongest. Units fight
   automatically and respawn at their original positions. Both rivers
   force skimmers through bridges. Rocky ridges halve the signal.
4. Pause to change orders, or give commands during play. Choose **Replay**
   to watch the current match from the beginning. Replay uses the same
   tick-stamped orders and pauses when it catches up. Restart clears the
   match and its replay.

| Key | Action |
| --- | --- |
| 1, 2, 3 | Select one squadron |
| 4 | Select all 150 skimmers |
| A, B, C | Rally at that relay |
| Arrow keys and Enter | Aim and confirm a map order |
| Space | Start, pause or resume |
| I | Toggle the signal overlay |
| R | Restart |

## How the game uses tensors

The [battle contract](../src/battle.prompt) defines a 32-row by 48-column
terrain grid and an influence tensor with shape `[2, 32, 48]`. The first
axis selects a team. Each unit contributes 4 at its current cell, then
3, 2 and 1 at successive Manhattan distances. Contributions add before
terrain attenuates them. A relay moves toward the stronger side by up to
three meter units per tick. Capture takes 30 meter units from neutral.
Opposing strength can damage exposed units.

The initial survey shows the entire force. Once the clock starts, the
chart hides enemies farther than six cells from a friendly unit or relay.
The overlay uses visible units only. Canvas draws the map and provides a
fallback for the optional [WebGPU overlay](../src/tidelock.wgsl).
The [HTML](../specs/src/tidelock.template.html.prompt),
[JavaScript](../specs/src/tidelock.js.prompt) and
[shader](../specs/src/tidelock.wgsl.prompt) have separate prompts.

## Four browser engines

[Build a browser edition](web-engines.md) from the same battle contract
using JavaScript, Rust, C++ or Python. Each runs the simulation in the
page. The Pyodide edition loads a versioned Python runtime. The other
three can be played offline from the exported HTML.

## Local engines

The launcher serves a single-player session on the loopback interface.
Use `--no-browser --port 0` to print an available local address. The page
sends the current frame and pending orders to `POST /step`. If a request
fails, the game pauses with the pending commands intact.

| Backend | How moves are calculated |
| --- | --- |
| `python` | Python game host and battle module |
| `javascript` | Node loads the JavaScript host and ES module used by the default browser edition |
| `rust` | Rust game host and battle module |
| `cpp` | C++ game host and battle module |
| `hybrid` | Python calls C++ through pybind11. C++ calls Rust for damage, C for unit packing and x86-64 assembly to clamp pressure. |

For an existing native build, choose its backend. To build an engine
first, supply its name to `--build`. The hybrid instance targets x86-64
Linux with the System V ABI and requires the C, C++ and Rust toolchains
and pybind11.

```sh
python3 -B play_tidelock.py --backend rust
python3 -B play_tidelock.py --build cpp --backend cpp
python3 -B play_tidelock.py --build hybrid --backend hybrid
```
