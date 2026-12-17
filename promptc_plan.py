"""Read-only, dependency-ordered invalidation for source snapshots."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from promptc_language import contract_parts, strategy
from promptc_project import OBJECTS, SLUG


def digest(path):
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def hashed(value):
    # Declaration order can determine argument order or record layout.
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def file_prompts(project, files):
    specs = {}
    for path in files:
        if path is not None and path.is_relative_to(project.root):
            relative = path.relative_to(project.root).as_posix()
            spec = project.root / "specs" / (relative + ".prompt")
            if spec.is_file():
                specs[relative] = digest(spec)
    return specs


def supplements(module):
    from promptc_trials import parse_suite, validate_suite
    from promptc_tune import validate_policy
    result = {}
    for suffix in (".test.prompt", ".bench.prompt"):
        path = module.path.with_suffix(suffix)
        if path.is_file():
            suite = parse_suite(path.read_text(encoding="utf-8"))
            validate_suite(suite, module.tree, path)
            if suffix == ".bench.prompt":
                validate_policy(suite)
            result[path.name] = digest(path)
            if "reference" in suite:
                ref = path.with_name(suite["reference"])
                result[ref.name] = digest(ref)
    return result


def inputs(mod, project, target, output, rules, extras, assets):
    options = project.options(target, mod.tree)
    files = [output]
    if options.get("layout") == "split":
        files.append(output.with_suffix(".hpp"))
    symbol = None
    if target in OBJECTS or project.native_targets(mod.path.stem):
        owner = mod.path.stem
        if target in OBJECTS:
            owner, symbol = project.native_caller(owner)
        files.append(output.parent / f"{owner}.abi.h")
    api, behavior, examples = contract_parts(mod.tree)
    bindings = {}
    for key, edge in project.edges(mod.path.stem).items():
        bindings[key] = dict(edge)
        if "prompt" in edge:
            bindings[key]["sha256"] = digest(project.root / edge["prompt"])
    sidecars = supplements(mod)
    test_files = [rules, *extras, *assets, *(mod.path.with_name(f) for f in sidecars)]
    return {"api": hashed(api), "behavior": hashed(behavior), "examples": hashed(examples),
            "target": hashed([target, options, bindings, symbol]),
            "file_prompts": file_prompts(project, files),
            "checks": hashed([sidecars, file_prompts(project, test_files)])}


@dataclass
class Step:
    module: object
    project: object
    target: str
    action: str
    reason: str
    lock: Path
    changed_api: bool

    def describe(self):
        return {"module": self.module.path.stem, "instance": self.project.instance, "target": self.target,
                "action": self.action, "reason": self.reason}


def plan(root, project, host, model=None):
    from promptc import compiler_hash, load_module, support_files
    steps = {}

    def visit(mod, selected, target):
        path = mod.path
        output, lock, _ = selected.paths(path, mod.tree, target)
        if lock in steps:
            return steps[lock]
        native = selected.native_targets(path.stem)
        deps = dict(mod.deps)
        for name in native:
            deps[name] = load_module(path.with_name(name + ".prompt"))
        children = {}
        for name, child in deps.items():
            lang = selected.target_for(name, target)
            child_project = child.project
            if child_project.name:
                child_project = (selected if (child_project.name, child_project.root) ==
                                 (selected.name, selected.root) else child_project.select_instance(SLUG[lang]))
            children[name] = visit(child, child_project, lang)
        saved = json.loads(lock.read_bytes()) if lock.is_file() else {}
        old = saved.get("inputs", {})
        if target in OBJECTS:
            rules, extras, assets = None, [path.with_name(f"{path.stem}_test.cpp")], []
        else:
            rules, extras, assets = support_files(path, target, mod.tree)
        now = inputs(mod, selected, target, output, rules, extras, assets)
        options = selected.options(target, mod.tree)
        _, layers = strategy(path, mod.tree, SLUG[target], options)
        changed_api = now["api"] != old.get("api")
        changed = [key for key in ("api", "behavior", "target", "file_prompts")
                   if now[key] != old.get(key)]
        if layers != saved.get("implementation_sha256", {}):
            changed.append("strategy")
        provider = saved.get("generation", {})
        if model and provider.get("model") and provider["model"] != model:
            changed.append("model")
        linked = selected.edges(path.stem)
        deps_changed = [n for n, child in children.items() if child.action != "reuse"
                        or saved.get("dependency_locks_sha256", {}).get(n) != digest(child.lock)]
        bindings = selected.bindings(path.stem, mod.tree)
        changed_contract = [name for name, child in children.items() if child.changed_api]
        compiler = compiler_hash(target, bool(bindings), bool(native or target in OBJECTS))
        if not output.is_file() or (options.get("layout") == "split" and not output.with_suffix(".hpp").is_file()):
            action, reason = "regenerate", "missing implementation"
        elif not saved:
            action, reason = "retest", "unlocked implementation"
        elif changed or changed_contract:
            action = "regenerate"
            reason = ", ".join(changed + [f"{name} API" for name in changed_contract])
        elif any(digest(output.parent / saved[key]) != saved[key + "_sha256"]
                 for key in ("header", "abi_header") if key in saved):
            action, reason = "retest", "header changed"
        elif digest(output) != saved["output_sha256"]:
            action, reason = "retest", "authored source changed"
        elif any(digest(output.parent / f"{key}.bind.cpp") != spec["wrapper_sha256"]
                 for key, spec in saved.get("bindings", {}).items()):
            action, reason = "relink", "binding wrapper changed"
        elif deps_changed:
            action = "relink" if linked or target != "Python" else "retest"
            reason = "changed dependency " + ", ".join(deps_changed)
        elif old.get("examples") != now["examples"] or old.get("checks") != now["checks"]:
            action, reason = "retest", "examples or checks changed"
        elif ((digest(rules) if rules else None) != saved.get("contract_tests_sha256")
              or {p.name: digest(p) for p in extras + assets} != saved.get("support_sha256", {})):
            action, reason = "retest", "test or asset changed"
        elif compiler != saved.get("compiler_sha256"):
            action, reason = "retest", "compiler changed"
        elif digest(path) != saved["source_sha256"] or selected.instance_hash != saved.get("instance_sha256", ""):
            action, reason = "relock", "metadata changed"
        else:
            action, reason = "reuse", "unchanged"
        steps[lock] = Step(mod, selected, target, action, reason, lock, changed_api)
        return steps[lock]

    visit(root, project, project.target_for(root.path.stem, host))
    return list(steps.values())
