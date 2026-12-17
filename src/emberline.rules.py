"""Exercise the Python browser host, turn command and offline export."""

from copy import deepcopy
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Timer
from urllib.parse import urlsplit


def check_server(command, page, examples):
    with subprocess.Popen([*command, "--no-browser", "--port", "0"], stdout=subprocess.PIPE,
                          text=True) as server:
        # Bound the initial read as well as each subsequent request.
        deadline = Timer(30, server.kill)
        deadline.start()
        try:
            url = urlsplit(server.stdout.readline().strip())
            if (url.scheme, url.hostname, url.path, url.query) != ("http", "127.0.0.1", "/", "live=1"):
                raise AssertionError(f"Expected a loopback game URL, got {url}")
            client = HTTPConnection(url.hostname, url.port, timeout=10)
            try:
                client.request("GET", "/?live=1")
                response = client.getresponse()
                if response.status != 200 or response.read() != page:
                    raise AssertionError("Live and offline pages differ")
                invalid = {"heat": [[-1]], "wind": 0, "row": 0, "column": 0}
                moves = [(invalid, 400, None)]
                moves.extend((case["given"], 200, case["expect"]["result"]) for case in examples)
                for move, status, expected in moves:
                    client.request("POST", "/step", json.dumps(move), {"Content-Type": "application/json"})
                    response = client.getresponse()
                    result = json.load(response)
                    if response.status != status or result.get("heat") != expected:
                        raise AssertionError(f"{move} produced HTTP {response.status} and {result}")
            finally:
                client.close()
        finally:
            deadline.cancel()
            server.terminate()


def main():
    candidate = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(candidate.parent))
    import emberline

    examples = json.load(sys.stdin)["functions"]["step"]["examples"]
    for case in examples:
        move = deepcopy(case["given"])
        result = emberline.step(**move)
        if result != case["expect"]["result"] or move != case["given"]:
            raise AssertionError(f"Bad result or mutated input for {case}")

    command = [sys.executable, "-B", "-E", "-s", str(candidate)]
    actual = subprocess.check_output([*command, "--step", "2", "0", "3"],
                                     input="5 0 -1 9\n", text=True, timeout=10)
    if json.loads(actual) != [[6, 4, -1, 2]]:
        raise AssertionError(actual)
    template = Path(__file__).with_name("emberline.template.html").read_bytes()
    script = Path(__file__).with_name("emberline.js").read_bytes()
    marker = b'<script src="emberline.js"></script>'
    if template.count(marker) != 1 or not script.strip():
        raise AssertionError("Expected a game script and one matching script tag")
    page = template.replace(marker, b"<script>" + script + b"</script>")
    with tempfile.TemporaryDirectory() as tmp:
        exported = Path(tmp) / "game.html"
        subprocess.run([*command, "--export", str(exported)], check=True, timeout=10)
        if exported.read_bytes() != page:
            raise AssertionError("Offline export did not inline the game script")
    check_server(command, page, examples)
    print("Passed Python turn, offline export and live browser protocol checks")


if __name__ == "__main__":
    main()
