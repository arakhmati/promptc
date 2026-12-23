"""Protocol for Tidelock's Python module loaded by Pyodide."""
import json


def pc_advance(arguments):
    return json.dumps(advance(*json.loads(arguments)), separators=(",", ":"))


def pc_influence(arguments):
    return json.dumps(compute_influence(*json.loads(arguments)), separators=(",", ":"))
