"""Workspace scaffolding and language-independent example calls."""
import json

import promptc_targets as targets

JSON_GUIDANCE = """
Provide a private command-line bridge reading one JSON request from stdin.
For {"function":"f","inputs":{"x":1}} call f with the given named inputs
and print {"result":value} as JSON. Include an "after" object with updated
named arguments for mutable inputs. For {"class":"C","calls":[["get",1]]}
apply each method to one fresh instance and print {"results":[value]}.
Keep these I/O effects outside the declared functions."""


def add_target(module, profile):
    from promptc import load_module, parse
    from promptc_project import PRIVATE_ONLY
    from dataclasses import replace
    project = module.project
    if not project.name or project.private or not profile or profile["name"] in PRIVATE_ONLY:
        raise ValueError("Choose a workspace module and one public language with --target")
    slug, target = profile["slug"], profile["name"]
    folder = project.root / "generated" / project.name / slug
    selected = replace(project, instance=slug, config={"instance": {"target": slug}})
    files = {folder / "instance.toml": f'[instance]\ntarget = "{slug}"\n'}
    for name in project.config["projects"][project.name]["modules"]:
        owner = load_module(module.path.with_name(name + ".prompt"))
        output, _, _ = selected.paths(owner.path, owner.tree, target)
        paths = [(output, "Source")]
        if target == "C++":
            paths.append((output.with_suffix(".hpp"), "Header"))
        for path, kind in paths:
            relative = path.relative_to(project.root).as_posix()
            members = [n for n, v in owner.tree.get("visibility", {}).items() if v == "public"]
            first = next((dict(f, function=k) for k, fn in owner.tree["functions"].items()
                          for f in fn["examples"]), None)
            given = {"module": name}
            expected = {"public": members}
            if first:
                given = {"function": first["function"], "inputs": first["given"]}
                expected = {"outputs": first["expect"]}
            def fields(values):
                return "".join(f"      {k}: {json.dumps(v)}\n" for k, v in values.items())
            role = "Declare the interface for" if kind == "Header" else "Implement"
            spec = (f"{kind}: {relative}\n  Behavior:\n"
                    f"    {role} {name}.prompt in {target}. Respect the declared types,\n"
                    "    effects and visibility. Keep implementation helpers private.\n"
                    f"  Examples:\n    Given:\n{fields(given)}    Expect:\n{fields(expected)}")
            parse(spec)
            files[project.root / "specs" / (relative + ".prompt")] = spec
    for path in files:
        if path.exists() or not path.resolve().is_relative_to(project.root):
            raise ValueError(f"Cannot create new instance at {path}")
    created = []
    try:
        for path, data in files.items():
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("x", encoding="utf-8") as f:
                created.append(path)
                f.write(data)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    print(f"Added {target} instance in {folder} and {len(files)-1} source specifications.")


def _inputs(tree, name, fn, given):
    inputs = fn["inputs"]
    defaults = tree.get("defaults", {}).get(name, {})
    if len(inputs) == 1:
        key, kind = next(iter(inputs.items()))
        if kind.partition("[")[0] in tree["classes"] and key not in given and (given or key not in defaults):
            given = {key: given}
    values = {**defaults, **given}
    return {key: values[key] for key in inputs}


def test(candidate, tree, settings, workspace, suite_path):
    """Only send the actual call and compare the observed results in PromptC."""
    from promptc import _select, example_count
    protocol = settings["protocol"] == "json"
    if protocol:
        targets.build(candidate, tree, settings, workspace=workspace)
    else:
        targets.test(candidate, tree, settings, workspace=workspace)
        if not suite_path.is_file():
            return
        if settings["adapter"] != "node":
            raise ValueError("Structured tests need protocol = 'json' or a built-in example runner")
        # Structured tests call the same exported functions as the Node example runner.
        settings = dict(settings, run=["node", "--input-type=module", "-e", """
import fs from 'node:fs'
import url from 'node:url'
const q = JSON.parse(fs.readFileSync(0, 'utf8'))
const mod = await import(url.pathToFileURL(process.argv[2]).href)
const before = JSON.stringify(q.inputs)
const result = await mod[q.function](...Object.values(q.inputs))
if (q.pure && before !== JSON.stringify(q.inputs)) throw Error('Mutated input')
process.stdout.write(JSON.stringify({{result: result ?? null}}))
""", "promptc", "{output}"])

    def call(request, field):
        raw = targets.request(candidate, settings, json.dumps(request) + "\n", workspace=workspace)
        try:
            response = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON from {candidate.name}: {error}") from error
        if not isinstance(response, dict) or field not in response:
            raise ValueError(f"Expected a JSON response with {field}")
        return response

    def compare(label, actual, expected):
        if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")

    if protocol:
        for name, fn in tree["functions"].items():
            for i, case in enumerate(fn["examples"], 1):
                given = _inputs(tree, name, fn, case["given"])
                response = call({"function": name, "inputs": given}, "result")
                for key, expected in case["expect"].items():
                    value, path = ((response.get("after", {}), key[6:]) if key.startswith("after.")
                                   else (response["result"], key))
                    try:
                        compare(f"{name} example {i} {key}", _select(value, path), expected)
                    except (KeyError, TypeError, AttributeError) as error:
                        raise ValueError(f"{name} example {i} missing {key}") from error
        for name, cls in tree["classes"].items():
            for i, case in enumerate(cls["examples"], 1):
                response = call({"class": name, "calls": case["given"]["calls"]}, "results")
                compare(f"{name} example {i}", response["results"], case["expect"]["results"])
        print(f"Passed {example_count(tree)} examples for {candidate.name}")
    if suite_path.is_file():
        from promptc_trials import exercise, parse_suite, validate_suite
        suite = parse_suite(suite_path.read_text(encoding="utf-8"))
        fn = validate_suite(suite, tree, suite_path)
        name = suite["function"]
        def invoke(**data):
            request = {"function": name, "inputs": _inputs(tree, name, fn, data)}
            if not protocol:
                request["pure"] = bool(fn.get("pure"))
            return call(request, "result")["result"]
        count = exercise(suite, suite_path, fn, invoke)
        print(f"Passed {count} structured cases for {candidate.name}")
