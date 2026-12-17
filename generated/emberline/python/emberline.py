"""Emberline browser host and single-turn command."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import webbrowser

__all__ = ["step", "main"]


def step(heat: list[list[int]], wind: int, row: int, column: int) -> list[list[int]]:
    # An offline export works even on a host without the native extension.
    import wildfire

    if not 0 <= wind <= 4:
        raise ValueError("Wind must be between 0 and 4")
    if not (0 <= row < len(heat) and 0 <= column < len(heat[0])) or heat[row][column] == -1:
        raise ValueError("Choose a cell on land")
    cooled = [line.copy() for line in heat]
    for dy, dx, amount in ((0, 0, 6), (-1, 0, 3), (1, 0, 3), (0, -1, 3), (0, 1, 3)):
        y, x = row + dy, column + dx
        if 0 <= y < len(heat) and 0 <= x < len(heat[0]) and heat[y][x] != -1:
            cooled[y][x] = max(0, heat[y][x] - amount)
    return wildfire.forecast(cooled, wind)


def _move(heat, wind, row, column):
    if (not isinstance(heat, list) or not heat or not isinstance(heat[0], list) or not heat[0]
            or any(not isinstance(line, list) or len(line) != len(heat[0]) for line in heat)
            or any(type(value) is not int or not -1 <= value <= 9 for line in heat for value in line)):
        raise ValueError("Expected a rectangular heat map with integer cells from -1 to 9")
    if any(type(value) is not int for value in (wind, row, column)):
        raise ValueError("Expected integer wind, row and column")
    return step(heat, wind, row, column)


def _page() -> bytes:
    path = Path(__file__).resolve().with_name("emberline.template.html")
    if not path.is_file():
        path = path.parents[3] / "src" / path.name
    template = path.read_bytes()
    marker = b'<script src="emberline.js"></script>'
    if template.count(marker) != 1:
        raise ValueError("Expected one emberline.js script in the template")
    script = path.with_name("emberline.js").read_bytes()
    return template.replace(marker, b"<script>" + script + b"</script>")


class _Handler(BaseHTTPRequestHandler):
    def _reply(self, status: int, content_type: str, data: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, **fields):
        self._reply(status, "application/json", json.dumps(fields).encode())

    def do_GET(self):
        if self.path.partition("?")[0] == "/":
            self._reply(200, "text/html; charset=utf-8", _page())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/step":
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024 * 1024:
                raise ValueError("Expected a JSON move up to 1 MiB")
            move = json.loads(self.rfile.read(size))
            if not isinstance(move, dict) or move.keys() != {"heat", "wind", "row", "column"}:
                raise ValueError("Expected heat, wind, row and column")
            result = _move(**move)
        except (ValueError, RecursionError) as error:
            self._json(400, error=str(error))
        except (ImportError, RuntimeError) as error:
            self._json(503, error=str(error))
        else:
            self._json(200, heat=result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--step", nargs=3, type=int, metavar=("WIND", "ROW", "COLUMN"),
                      help="apply one zero-based move to a map read from stdin")
    mode.add_argument("--export", type=Path, metavar="FILE", help="save the offline game")
    parser.add_argument("--port", type=int, default=0, help="local server port")
    parser.add_argument("--no-browser", action="store_true", help="print the URL without opening it")
    args = parser.parse_args()
    if args.step is not None:
        try:
            heat = [list(map(int, line.split())) for line in sys.stdin if line.strip()]
            print(json.dumps(_move(heat, *args.step)))
        except ValueError as error:
            parser.error(str(error))
    elif args.export is not None:
        args.export.write_bytes(_page())
    else:
        with ThreadingHTTPServer(("127.0.0.1", args.port), _Handler) as server:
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
