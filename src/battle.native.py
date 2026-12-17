"""Run the independent native test client."""
import subprocess
import sys

if subprocess.check_output([sys.argv[1]], timeout=20).strip() != b"ok":
    raise AssertionError("Native influence or frame test failed")
