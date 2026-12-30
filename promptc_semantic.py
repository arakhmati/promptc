"""Static evidence for Python file prompts. A clean report cannot prove equivalence."""

import ast
import json
from pathlib import Path
import re


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda)
_ARITHMETIC = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.MatMult)

# The language of a prompt is open-ended. These cues only guide human review.
_CUES = {
    "return": (r"\b(returns?|yields?|results?|outputs?|produces?|gives?)\b",
               "Describe the returned value or yielded items."),
    "calculation": (r"[*×÷−/%]|\w\s*[+-]\s*\w|\b(add\w*|sum\w*|subtract\w*|minus|plus|double\w*|twice|"
                    r"halv\w*|half|multipl\w*|product|times|divid\w*|division|difference|"
                    r"remainder|modulo|power|square\w*|mean|average|formula|round\w*|absolute)\b",
                    "State the formula and how the inputs affect the result."),
    "validation": (r"[<>≤≥]|\b(valid\w*|invalid\w*|checks?|requires?|reject\w*|must|only|"
                   r"constraints?|bounds?|range|positive|negative|nonnegative|raises?)\b",
                   "Describe which inputs are allowed and which are rejected."),
    "error": (r"\b(\w*error\w*|\w*exception\w*|rais\w*|reject\w*|fail\w*|catch\w*|fallback)\b",
              "Specify the failure type or recovery behavior."),
    "edge-case": (r"[<>≤≥]|\b(0|empty|none|null|zero|negative|positive|nonnegative|"
                  r"edge|boundary|bounds?|limits?|minimum|maximum|missing|absent)\b",
                  "Document what happens at the boundary or for empty inputs."),
    "invariant": (r"\b(invariants?|always|never|must|remains?|preserv\w*|unchanged|"
                  r"assert\w*|ensur\w*|guarantee\w*)\b",
                  "State the invariant checked by the assertion."),
}


def _symbols(body, owner=""):
    for node in body:
        if not isinstance(node, (*_FUNCTIONS, ast.ClassDef)) or node.name.startswith("_"):
            continue
        name = owner + node.name
        if isinstance(node, ast.ClassDef):
            init = next((n for n in node.body if isinstance(n, _FUNCTIONS)
                         and n.name == "__init__"), None)
            yield name, "class", node, init
            yield from _symbols(node.body, name + ".")
        else:
            yield name, "method" if owner else "function", node, node


def _parameters(function, kind):
    if function is None:
        return []
    args = function.args
    positional = args.posonlyargs + args.args
    if kind != "function" and not any(isinstance(d, ast.Name) and d.id == "staticmethod"
                                      for d in function.decorator_list):
        positional = positional[1:]
    return [arg for arg in [*positional, args.vararg, *args.kwonlyargs, args.kwarg] if arg]


def _body_nodes(function):
    """Inspect executable statements without attributing local helpers to the caller."""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        if not isinstance(node, _SCOPES):
            yield node
            stack.extend(ast.iter_child_nodes(node))


def _signals(function):
    for node in _body_nodes(function):
        if isinstance(node, (ast.Return, ast.Yield, ast.YieldFrom)) and node.value is not None:
            yield "return", node.lineno
        if isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, _ARITHMETIC):
            yield "calculation", node.lineno
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in {"sum", "pow", "round", "divmod", "abs"}):
            yield "calculation", node.lineno
        if isinstance(node, (ast.Raise, ast.ExceptHandler)):
            yield "error", node.lineno
        if isinstance(node, ast.Assert):
            yield "invariant", node.lineno
        if isinstance(node, ast.If) and any(isinstance(stmt, (ast.Raise, ast.Return))
                                            for stmt in node.body):
            yield "validation", node.lineno
        if isinstance(node, (ast.If, ast.IfExp, ast.Assert, ast.While)):
            for test in ast.walk(node.test):
                if (isinstance(test, (ast.Compare, ast.Not))
                        or isinstance(test, ast.Call) and isinstance(test.func, ast.Name)
                        and test.func.id == "len"):
                    yield "edge-case", node.lineno
                    break


def _words(text):
    return set(re.findall(r"\w+", text))


def analyze(source: str, code: str, spec: dict) -> list[dict]:
    """Return per-symbol findings for a resolved file prompt, without running code."""
    if Path(source).suffix.lower() not in {".py", ".pyw"}:
        return [dict(category="unsupported", code="unsupported-language", line=1,
                     message="Only Python is analyzed. Review this source manually.")]
    try:
        module = ast.parse(code, filename=source)
    except (SyntaxError, RecursionError, ValueError) as exc:
        return [dict(category="unsupported", code="syntax-error", line=getattr(exc, "lineno", 1) or 1,
                     message=f"Cannot analyze Python syntax: {exc}")]

    paragraphs = [(part, _words(part)) for part in re.split(r"\n\s*\n", spec["behavior"])]
    examples = []
    for pair in spec.get("examples", []):
        if pair.get("expect") and isinstance(pair.get("given"), dict):
            text = json.dumps([pair["given"], pair["expect"]], ensure_ascii=False)
            examples.append((text, _words(text), pair["given"]))

    findings = []
    symbols = list(_symbols(module.body))
    for name, kind, node, function in symbols:
        def report(category, rule, line, message):
            findings.append(dict(category=category, code="missing-" + rule, line=line,
                                 symbol=name, message=f"{name}: {message}"))

        parameters = _parameters(function, kind)
        inputs = {arg.arg for arg in parameters}
        # Restrict cues to matching passages and examples in multi-symbol files.
        names = {node.name} | inputs
        relevant = [part for part, words in paragraphs if len(symbols) == 1 or names & words]
        cases = [text for text, words, given in examples
                 if names & words or len(symbols) == 1 and not inputs and not given]
        evidence = "\n".join(relevant + cases)
        words = _words(evidence)
        if node.name not in words:
            report("deterministic", "symbol", node.lineno, f"Name the public {kind} in the prompt.")
        for arg in parameters:
            if arg.arg not in words:
                report("deterministic", "parameter", arg.lineno,
                       f"Describe parameter {arg.arg} or use it in an example.")
        if not cases:
            report("heuristic", "example", node.lineno,
                   "Add a Given/Expect example naming the symbol or an input.")
        if function is not None:
            first = {}
            for rule, line in _signals(function):
                first[rule] = min(line, first.get(rule, line))
            for rule, (pattern, message) in _CUES.items():
                if rule in first and not re.search(pattern, evidence, re.IGNORECASE):
                    report("heuristic", rule, first[rule], message)
    return sorted(findings, key=lambda row: (row["line"], row["symbol"], row["code"]))
