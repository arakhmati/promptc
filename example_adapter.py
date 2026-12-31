"""Observe PromptC's formula evaluator and inclusive numeric comparison."""
import json
import sys

from promptc_formulas import evaluate


def observe(name, inputs):
    if name == "rounding":
        return dict(inputs, result=evaluate("round(value)", inputs))
    if name == "limit":
        from promptc_audit import compare

        actual, expected = inputs["actual"], inputs["expected"]
        target = {"allclose": expected, "atol": inputs["atol"], "rtol": inputs["rtol"]}
        failures = list(compare({"value": actual}, {"value": target}, {}, {}))
        return dict(inputs, result=abs(actual - expected), accepted=not failures)
    raise ValueError(f"Unknown scenario: {name}")


if __name__ == "__main__":
    request = json.load(sys.stdin)
    if request["kind"] != "scenario":
        raise ValueError("Expected a scenario")
    json.dump(observe(request["name"], request["given"]), sys.stdout, allow_nan=False)
