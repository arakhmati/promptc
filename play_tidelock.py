"""A single-player game on loopback. Export a standalone browser edition with --export."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.machinery import EXTENSION_SUFFIXES
import json
import os
from pathlib import Path
import subprocess
import sys
import webbrowser

ROOT = Path(__file__).resolve().parent
RELAYS = ((12, 6), (24, 16), (35, 25))
NATIVE = ("rust", "cpp", "hybrid")


def page():
    src = ROOT / "src"
    html = (src / "tidelock.template.html").read_text(encoding="utf-8")
    script = (src / "tidelock.js").read_text(encoding="utf-8")
    shader = (src / "tidelock.wgsl").read_text(encoding="utf-8")
    tag = '<script src="tidelock.js"></script>'
    if html.count(tag) != 1 or script.count("/*TIDELOCK_SHADER*/") != 1:
        raise ValueError("Expected one script tag and one shader slot")
    return html.replace(tag, "<script>" + script.replace("/*TIDELOCK_SHADER*/", shader) + "</script>").encode()


def command(backend):
    folder = ROOT / "build" / "tidelock" / backend
    if backend == "python":
        folder = ROOT / "generated" / "tidelock" / backend
    if backend in ("python", "hybrid"):
        if backend == "hybrid" and not any((folder / ("battle"+s)).is_file() for s in EXTENSION_SUFFIXES):
            raise RuntimeError("Missing native battle extension. Run with --build hybrid")
        return [sys.executable, "-B", "-E", "-s", str(folder / "tidelock.py")]
    exe = folder / ("tidelock.exe" if os.name == "nt" else "tidelock")
    if not exe.is_file():
        raise RuntimeError(f"Missing engine. Run with --build {backend}")
    return [str(exe)]


def terrain(x, y):
    if x in (15,16,31,32) and not (4 <= y <= 8 or 14 <= y <= 17 or 23 <= y <= 27):
        return 2
    return int((31*x + 17*y + 7*x*y) % 23 < 3)


def expand(words):
    if not isinstance(words, list) or len(words) != 922 or not all(type(n) is int for n in words):
        raise ValueError("Expected a complete battle frame")
    return dict(tick=words[0], winner=words[1], score=words[2:4],
                bases=[[x,y,*words[4+i*2:6+i*2]] for i,(x,y) in enumerate(RELAYS)],
                rally=[words[i:i+2] for i in range(10,22,2)],
                units=[[i,i//150,*words[22+3*i:25+3*i]] for i in range(300)],
                terrain=[[terrain(x,y) for x in range(48)] for y in range(32)])


def row(values, *bounds):
    if not isinstance(values, list) or len(values) != len(bounds) or not all(
            type(x) is int and a <= x <= b for x,(a,b) in zip(values,bounds)):
        raise ValueError("Invalid game state or order")
    return values


def pack(state):
    if state is None:
        return []
    if not isinstance(state, dict) or any(not isinstance(state.get(k), list) or len(state[k]) != n
                                          for k,n in (("bases",3),("rally",6),("units",300))):
        raise ValueError("Expected 300 units, six rallies and three bases")
    frame = row([state.get("tick"),state.get("winner")], (0,10**9),(-1,1))
    frame.extend(row(state.get("score"),(0,452),(0,452)))
    for i,(x,y) in enumerate(RELAYS):
        frame.extend(row(state["bases"][i],(x,x),(y,y),(-1,1),(-30,30))[2:])
    for target in state["rally"]:
        frame.extend(row(target,(0,47),(0,31)))
    for i,unit in enumerate(state["units"]):
        team = i//150
        frame.extend(row(unit,(i,i),(team,team),(0,47),(0,31),(1,5))[2:])
    return frame


def step(argv, data):
    if not isinstance(data, dict) or set(data) != {"state","orders","steps"}:
        raise ValueError("Expected state, orders and steps")
    orders = data["orders"]
    if not isinstance(orders, list) or len(orders) > 1024:
        raise ValueError("Expected up to 1024 commands")
    request = row([data["steps"]], (0,4)) + [len(orders)]
    for order in orders:
        request.extend(row(order,(0,3),(0,47),(0,31)))
    request.extend(pack(data["state"]))
    result = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, timeout=10,
                            input=" ".join(map(str, request)))
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-250:] or "Simulation failed")
    return expand(json.loads(result.stdout))


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, kind="application/json"):
        if kind == "application/json":
            data = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.partition("?")[0] == "/":
            return self.reply(200, self.server.game, "text/html; charset=utf-8")
        self.send_error(404)

    def do_POST(self):
        if self.path != "/step":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 131072:
                raise ValueError("Expected at most 128 KiB")
            state = step(self.server.engine, json.loads(self.rfile.read(size)))
        except (ValueError, RecursionError) as exc:
            self.reply(400, {"error":str(exc)})
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            self.reply(503, {"error":str(exc)})
        else:
            self.reply(200, state)


def serve(port, backend):
    engine = command(backend)
    step(engine, {"state":None,"orders":[],"steps":0})
    html = page()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.game = html
    server.engine = engine
    return server


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--export", type=Path)
    cli.add_argument("--backend", choices=("python", *NATIVE), default="python")
    cli.add_argument("--build", nargs="+", choices=NATIVE, default=[])
    cli.add_argument("--port", type=int, default=0)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    if args.export:
        args.export.write_bytes(page())
        return
    if not 0 <= args.port <= 65535:
        cli.error("Invalid port")
    for name in dict.fromkeys(args.build):
        subprocess.run([sys.executable,"-B","promptc.py","build","src/tidelock.prompt","--instance",name],
                       cwd=ROOT, check=True)
    with serve(args.port, args.backend) as server:
        url = f"http://127.0.0.1:{server.server_port}/?live=1"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
