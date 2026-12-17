"""Smoke test the executable's integer protocol."""
import json
import subprocess
import sys


def run(words):
    output = subprocess.check_output([sys.argv[1]], input=" ".join(map(str, words)), text=True, timeout=10)
    return json.loads(output)


initial = run([0,0])
assert len(initial) == 922 and initial[:4] == [0,-1,0,0]
after = run([1,1,3,24,16,*initial])
assert after[0] == 1 and after[10:16] == [24,16]*3
