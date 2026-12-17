"""Play Emberline in a browser with a choice of local simulation engines."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.machinery import EXTENSION_SUFFIXES
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs
import webbrowser


ROOT = Path(__file__).resolve().parent
PYTHON = [sys.executable, "-B", "-E", "-s"]
LABELS = {"python": "Python", "rust": "Rust", "cpp": "C++", "hybrid": "Python + C++ + CUDA"}
OPTIONAL = ("rust", "cpp", "hybrid")
MAX_BODY = 1024 * 1024

# The staged host imports wildfire by name. Pin that import to the chosen
# extension before running the host, with no site packages or project search path.
LOAD_EXTENSION = """
import importlib.machinery, importlib.util, runpy, sys
extension, player = sys.argv[1:3]
spec = importlib.util.spec_from_file_location('wildfire', extension)
if not isinstance(spec.loader, importlib.machinery.ExtensionFileLoader):
    raise ImportError('Expected the wildfire native extension')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sys.modules['wildfire'] = module
sys.argv = sys.argv[2:]
runpy.run_path(player, run_name='__main__')
"""


def command(name):
    if name == "python":
        folder = ROOT / "generated/emberline/python"
        if not (folder / "wildfire.py").is_file():
            raise RuntimeError("Missing generated Python forecast")
        return [*PYTHON, str(folder / "emberline.py")]
    if name not in OPTIONAL:
        raise ValueError("Unknown backend")
    folder = ROOT / "build/emberline" / name
    if name == "hybrid":
        player = folder / "emberline.py"
        for suffix in EXTENSION_SUFFIXES:
            extension = folder / ("wildfire" + suffix)
            if player.is_file() and extension.is_file():
                return [*PYTHON, "-I", "-S", "-c", LOAD_EXTENSION, str(extension), str(player)]
    else:
        player = folder / ("emberline.exe" if os.name == "nt" else "emberline")
        if player.is_file():
            return [str(player)]
    raise RuntimeError(f"Missing build. Run play_emberline.py --build {name}")


def run(argv, stdin=""):
    try:
        result = subprocess.run(argv, input=stdin, capture_output=True, text=True,
                                errors="replace", timeout=10, cwd=ROOT)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Engine timed out after 10 seconds") from error
    except OSError as error:
        raise RuntimeError(str(error)) from error
    if result.returncode:
        reason = result.stderr.strip().splitlines()
        raise RuntimeError(reason[-1][:240] if reason else f"Engine exited with {result.returncode}")
    return result.stdout


def export_page():
    with TemporaryDirectory() as folder:
        page = Path(folder) / "game.html"
        run([*command("python"), "--export", str(page)])
        return page.read_bytes()


def grid(data):
    return (isinstance(data, list) and data and isinstance(data[0], list) and data[0]
            and all(isinstance(line, list) and len(line) == len(data[0])
                    and all(type(v) is int and -1 <= v <= 9 for v in line) for line in data))


def validate(move):
    if not isinstance(move, dict) or move.keys() != {"heat", "wind", "row", "column"}:
        raise ValueError("Expected heat, wind, row and column")
    heat, wind, row, col = (move[k] for k in ("heat", "wind", "row", "column"))
    if not grid(heat):
        raise ValueError("Expected a rectangle of integers from -1 to 9")
    if any(type(v) is not int for v in (wind, row, col)) or not 0 <= wind <= 4:
        raise ValueError("Expected integer coordinates and wind from 0 to 4")
    if not (0 <= row < len(heat) and 0 <= col < len(heat[0])) or heat[row][col] == -1:
        raise ValueError("Choose land on the map")


def step(argv, heat, wind, row, column):
    rows = "".join(" ".join(map(str, line)) + "\n" for line in heat)
    raw = run([*argv, "--step", str(wind), str(row), str(column)], rows)
    try:
        result = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise RuntimeError("Engine returned invalid JSON") from error
    if (not grid(result) or len(heat) != len(result) or len(heat[0]) != len(result[0])
            or any((a == -1) != (b == -1) for x, y in zip(heat, result) for a, b in zip(x, y))):
        raise RuntimeError("Engine returned an invalid forecast")
    return result


def discover():
    commands, backends = {}, []
    for name, label in LABELS.items():
        reason = ""
        try:
            argv = command(name)
            if step(argv, [[5, 0, -1, 9]], 2, 0, 3) != [[6, 4, -1, 2]]:
                raise RuntimeError("Incorrect result on the sample turn")
            commands[name] = argv
        except RuntimeError as error:
            reason = str(error)
        backends.append(dict(id=name, label=label, available=name in commands, reason=reason))
    return commands, backends


class GameServer(ThreadingHTTPServer):
    def __init__(self, port, selected):
        self.commands, backends = discover()
        self.status = {"selected": selected, "backends": backends}
        if selected not in self.commands:
            reason = next(b["reason"] for b in backends if b["id"] == selected)
            raise RuntimeError(f"{LABELS[selected]} unavailable: {reason}")
        self.page = export_page()
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, kind="application/json"):
        if kind == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/":
            self.reply(200, self.server.page, "text/html; charset=utf-8")
        elif path == "/backends":
            self.reply(200, self.server.status)
        else:
            self.send_error(404)

    def do_POST(self):
        path, _, query = self.path.partition("?")
        if path != "/step":
            self.send_error(404)
            return
        try:
            args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=1)
            name = args["backend"][0] if "backend" in args else self.server.status["selected"]
            if args.keys() - {"backend"} or name not in LABELS:
                raise ValueError("Unknown backend")
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("Expected a JSON move up to 1 MiB")
            move = json.loads(self.rfile.read(size))
            validate(move)
            if name not in self.server.commands:
                raise RuntimeError(f"{LABELS[name]} unavailable")
            result = step(self.server.commands[name], **move)
        except (ValueError, RecursionError) as error:
            self.reply(400, {"error": str(error)})
        except RuntimeError as error:
            self.reply(503, {"error": str(error)})
        else:
            self.reply(200, {"heat": result})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=LABELS, default="python", help="initial engine")
    parser.add_argument("--port", type=int, default=0, help="loopback port, 0 to choose an available port")
    parser.add_argument("--no-browser", action="store_true", help="print the URL without opening it")
    parser.add_argument("--build", nargs="*", metavar="INSTANCE",
                        help="build rust, cpp or hybrid before playing (all three if unnamed)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Port must be between 0 and 65535")
    if args.build is not None:
        if set(args.build) - set(OPTIONAL):
            parser.error("Expected --build followed by rust, cpp or hybrid")
        for name in dict.fromkeys(args.build or OPTIONAL):
            subprocess.run([*PYTHON, "promptc.py", "build", "src/emberline.prompt", "--instance", name],
                           cwd=ROOT, check=True)
    with GameServer(args.port, args.backend) as server:
        url = f"http://127.0.0.1:{server.server_port}/?live=1"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
