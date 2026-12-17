"""Parse .prompt specifications, run their examples, and pin Python snapshots."""

import argparse
import ast
from collections import deque
from dataclasses import asdict, dataclass
import hashlib
import importlib.util
import json
import keyword
from pathlib import Path
from random import Random
import re
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

INSTRUCTION = """Implement the AST as one Python 3.10 standard-library module.
Return raw source only. Preserve the declared names, fields, argument order
and behavior. Records must support keyword construction. Helpers are welcome.
Examples are illustrative calls, with partial expectations on the result.
A single record argument may have its fields written directly under given.
An expected key of result denotes the whole return value. Dotted keys select
fields. The runner supplies actual RNG objects for random generator inputs.
Avoid side effects on import."""

IDENT = r"[A-Za-z_]\w*"


def parse(source):
    """Parse the declaration grammar. Behavior stays ordinary English."""
    lines = [(i, line.rstrip()) for i, line in enumerate(source.splitlines(), 1)
             if line.strip()]
    if not lines or not re.fullmatch(r"Language: (Python|Rust)", lines[0][1]):
        raise ValueError("Expected Language: Python or Rust")
    tree = {"language": lines[0][1].split()[1], "structs": {}, "functions": {}}
    pos = 1

    def peek():
        return lines[pos][1] if pos < len(lines) else None

    def error(reason):
        line = lines[pos][0] if pos < len(lines) else lines[-1][0] + 1
        return ValueError(f"Line {line}: {reason}")

    def take(header):
        nonlocal pos
        if peek() != header:
            raise error(f"Expected {header.strip()}")
        pos += 1

    def fields(indent, *, data=False, paths=False):
        nonlocal pos
        values = {}
        key = IDENT + (rf"(?:\.{IDENT})*" if paths else "")
        while peek() and peek().startswith(" " * indent):
            match = re.fullmatch(" " * indent + rf"({key}): +(.+)", peek())
            if not match:
                raise error("Expected an indented name and value")
            name, value = match.groups()
            if name in values:
                raise error(f"Duplicate field {name}")
            if data:
                try:
                    value = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise error(f"Example value for {name} must be JSON ({exc.msg})") from exc
            values[name] = value
            pos += 1
        return values

    if (peek() or "").startswith("Uses:"):
        names = [name.strip() for name in peek()[5:].split(",")]
        if any(not re.fullmatch(IDENT, name) or keyword.iskeyword(name) for name in names):
            raise error("Expected a comma-separated list of sibling module names")
        if len(names) != len(set(names)):
            raise error("Duplicate module in Uses")
        tree["uses"] = names
        pos += 1

    while peek():
        head = re.fullmatch(rf"(Struct|Function) ({IDENT}):", peek())
        if not head:
            raise error("Expected a Struct or Function declaration")
        kind, name = head.groups()
        if name in tree["structs"] or name in tree["functions"]:
            raise error(f"Duplicate declaration {name}")
        pos += 1
        if kind == "Struct":
            tree["structs"][name] = fields(2)
            continue
        take("  Inputs:")
        inputs = fields(4)
        if not peek() or not peek().startswith("  Returns: "):
            raise error(f"Missing Returns in {name}")
        returns = peek().split(": ", 1)[1].strip()
        pos += 1
        take("  Behavior:")
        body = []
        while peek() and peek().startswith("    "):
            if body and lines[pos][0] > lines[pos - 1][0] + 1:
                body.append("")
            body.append(peek()[4:])
            pos += 1
        if not body:
            raise error(f"Missing behavior in {name}")
        examples = []
        if peek() == "  Examples:":
            pos += 1
            while peek() == "    Given:":
                pos += 1
                given = fields(6, data=True)
                take("    Expect:")
                expect = fields(6, data=True, paths=True)
                if not expect:
                    raise error(f"Expected at least one result in {name}")
                examples.append({"given": given, "expect": expect})
            if not examples:
                raise error(f"Missing Given and Expect in {name}")
        tree["functions"][name] = {
            "inputs": inputs, "returns": returns, "behavior": "\n".join(body),
            "examples": examples,
        }
    return tree


class _Draws:
    """A finite sequence of indices for choice() and values for random()."""

    def __init__(self, data):
        self.choices = deque(data.get("choices", []))
        self.draws = deque(data.get("draws", []))

    def choice(self, items):
        if not self.choices:
            raise ValueError("unexpected call to rng.choice")
        return items[self.choices.popleft()]

    def random(self):
        if not self.draws:
            raise ValueError("unexpected call to rng.random")
        return self.draws.popleft()


def _arguments(module, structs, inputs, given):
    scripted = []

    def make(kind, value):
        if kind in structs:
            record = {field: make(structs[kind][field], v) for field, v in value.items()}
            return getattr(module, kind)(**record)
        if kind == "random generator":
            if "seed" in value:
                return Random(value["seed"])
            rng = _Draws(value)
            scripted.append(rng)
            return rng
        if isinstance(value, list) and kind.startswith(("tuple", "immutable ")):
            def freeze(item):
                return tuple(map(freeze, item)) if isinstance(item, list) else item
            return freeze(value)
        return value

    if len(inputs) == 1:
        key, kind = next(iter(inputs.items()))
        if kind in structs and key not in given:
            given = {key: given}
    if given.keys() != inputs.keys():
        raise ValueError(f"expected inputs {list(inputs)}, got {list(given)}")
    return [make(t, given[k]) for k, t in inputs.items()], scripted


def _select(result, path):
    value = result
    if path != "result":
        for field in path.split("."):
            value = value[field] if isinstance(value, dict) else getattr(value, field)
    return json.loads(json.dumps(value, default=asdict))


def _run_examples(tree, candidate):
    """Run inside a child interpreter. The example data is never evaluated as code."""
    sys.dont_write_bytecode = True
    if tree.get("uses"):
        sys.path.insert(0, str(candidate.resolve().parent))
    spec = importlib.util.spec_from_file_location("_promptc_candidate", candidate)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    count = 0
    for name, fn in tree["functions"].items():
        for i, case in enumerate(fn["examples"], 1):
            try:
                args, scripts = _arguments(module, tree["structs"], fn["inputs"], case["given"])
                result = getattr(module, name)(*args)
                for path, expected in case["expect"].items():
                    actual = _select(result, path)
                    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
                        raise ValueError(f"{path}: expected {expected!r}, got {actual!r}")
                if any(s.choices or s.draws for s in scripts):
                    raise ValueError("unused scripted random values")
            except Exception as exc:
                raise ValueError(f"{name} example {i}: {exc}") from exc
            count += 1
    print(f"Passed {count} examples for {candidate.name}", flush=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(code, tree, filename="<generated>"):
    module = ast.parse(code)
    compile(module, filename, "exec")
    declarations = {item.name: item for item in module.body if isinstance(item, (ast.ClassDef, ast.FunctionDef))}
    for name, fields in tree["structs"].items():
        cls = declarations.get(name)
        if not isinstance(cls, ast.ClassDef) or list(fields) != [
            part.target.id for part in cls.body if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name)
        ]:
            raise ValueError(f"Wrong structure {name}")
    for name, fn in tree["functions"].items():
        func = declarations.get(name)
        if not isinstance(func, ast.FunctionDef) or [a.arg for a in func.args.args] != list(fn["inputs"]):
            raise ValueError(f"Wrong function signature {name}")


@dataclass(frozen=True)
class _Dependency:
    tree: dict
    code: bytes
    lock_sha256: str


def generate(args, tree, modules):
    if args.fixture:
        data = args.fixture.read_bytes()
        return data, {"provider": "offline fixture", "model": None, "sha256": digest(data)}
    instruction = INSTRUCTION
    if modules:
        instruction += "\nImport the local modules in uses by name. Their specifications follow.\n"
        instruction += json.dumps({name: mod.tree for name, mod in modules.items()}, ensure_ascii=False)
        instruction += "\nImplement only the following module."
    body = {"model": args.model, "stream": False, "options": {"temperature": 0},
            "prompt": instruction + "\n" + json.dumps(tree, ensure_ascii=False)}
    req = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=180) as response:
        result = json.load(response)
    return result["response"].encode(), {"provider": "local Ollama", "model": args.model,
            "reported_model": result.get("model"), "temperature": 0}


def run_tests(tree, candidate, rules):
    if any(fn["examples"] for fn in tree["functions"].values()):
        subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "_examples", str(candidate)],
            input=json.dumps(tree).encode("utf-8"), check=True, timeout=30,
        )
    elif not rules:
        print("No executable examples or external tests. Checked interface only.")
    if rules:
        subprocess.run([sys.executable, "-I", "-B", str(rules), str(candidate)],
                       check=True, timeout=30)


def accept(output, code, lock, record, tree, rules, modules):
    """Test a staged copy before replacing the accepted implementation and lock."""
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        staged = Path(folder) / output.name
        staged.write_bytes(code)
        for name, mod in modules.items():
            (staged.parent / f"{name}.py").write_bytes(mod.code)
        run_tests(tree, staged, rules)
        if staged.read_bytes() != code:
            raise ValueError("The staged source changed during testing")
        next_lock = Path(folder) / lock.name
        next_lock.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        previous = output.read_bytes() if output.exists() else None
        staged.replace(output)
        try:
            next_lock.replace(lock)
        except OSError:
            if previous is None:
                output.unlink()
            else:
                output.write_bytes(previous)
            raise
    print("Accepted", output)


def run():
    if sys.argv[1:2] == ["_examples"]:
        _run_examples(json.load(sys.stdin.buffer), Path(sys.argv[2]))
        return

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["ast", "build", "verify", "test", "regenerate", "accept-authored"])
    cli.add_argument("source", type=Path, nargs="?", help="default: the only .prompt in this directory")
    cli.add_argument("--function", help="print a single function with ast")
    providers = cli.add_mutually_exclusive_group()
    providers.add_argument("--fixture", type=Path, help="replay a saved Python response")
    providers.add_argument("--model", help="installed model name for local Ollama")
    args = cli.parse_args()
    src = args.source
    if src is None:
        prompts = list(Path(".").glob("*.prompt"))
        if len(prompts) != 1:
            cli.error("Specify a .prompt file when the directory has zero or multiple prompts")
        src = prompts[0]
    if src.suffix != ".prompt":
        cli.error("Expected a .prompt file")
    if args.function and args.action != "ast":
        cli.error("--function is available for ast")
    if (args.model or args.fixture) and args.action != "regenerate":
        cli.error("--model and --fixture are available for regenerate")

    if args.action == "ast":
        tree = parse(src.read_text(encoding="utf-8"))
        if args.function:
            if args.function not in tree["functions"]:
                cli.error(f"Unknown function {args.function}")
            tree = {args.function: tree["functions"][args.function]}
        print(json.dumps(tree, indent=2))
        return
    if args.action == "regenerate" and not (args.model or args.fixture):
        cli.error("Choose --model or --fixture")
    build(src, args, {})


def build(src, args, modules, parents=()):
    """Verify dependencies once, from the leaves up. Only the requested module may change."""
    action = "verify" if parents else args.action
    source = src.read_bytes()
    tree = parse(source.decode("utf-8"))
    if tree["language"] != "Python":
        raise ValueError("This driver implements only the Python backend")

    chain = parents + (src.stem,)
    for name in tree.get("uses", []):
        if name in chain:
            raise ValueError("Module cycle: " + " -> ".join(chain + (name,)))
        if name not in modules:
            dep = src.with_name(f"{name}.prompt")
            modules[name] = build(dep, args, modules, chain)

    output = src.with_suffix(".py")
    lock = src.with_suffix(".lock.json")
    rules = next((p for p in (src.with_suffix(".rules.py"), src.with_name("rules.py"))
                  if p.is_file() and p != output), None)
    if action == "regenerate":
        code, provider = generate(args, tree, modules)
    else:
        code = output.read_bytes()
        if action == "test":
            check(code, tree, output.name)
            run_tests(tree, output, rules)
            return
        if action == "accept-authored":
            provider = {"provider": "Codex-authored snapshot", "model": None}
        else:
            lock_bytes = lock.read_bytes()
            saved = json.loads(lock_bytes)
            provider = saved["generation"]

    record = {
        "format": 2, "target": tree["language"], "source": src.name, "output": output.name,
        "source_sha256": digest(source), "output_sha256": digest(code),
        "compiler_sha256": digest(Path(__file__).read_bytes()),
        "contract_tests_sha256": digest(rules.read_bytes()) if rules else None,
        "example_count": sum(len(fn["examples"]) for fn in tree["functions"].values()),
        "generation": provider,
    }
    if tree.get("uses"):
        record["dependency_locks_sha256"] = {name: modules[name].lock_sha256 for name in tree["uses"]}
    if action in ("build", "verify"):
        if record != saved:
            raise ValueError(f"Stale snapshot for {src.name}")
        check(code, tree, output.name)
        if parents:
            return _Dependency(tree, code, digest(lock_bytes))
        print("Verified", output)
        return
    check(code, tree, output.name)
    accept(output, code, lock, record, tree, rules, modules)


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
