"""Observe PromptC's formula evaluator using the application scenario protocol."""
import json
import sys

from promptc_formulas import evaluate


EXPRESSIONS = {"rounding": "round(value)", "limit": "atol + rtol * abs(expected)"}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    if request["kind"] != "scenario":
        raise ValueError("Expected a scenario")
    inputs = request["given"]
    value = evaluate(EXPRESSIONS[request["name"]], inputs)
    json.dump(dict(inputs, result=value), sys.stdout, allow_nan=False)
