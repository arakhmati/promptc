"""Data-driven language targets. Resolving a profile never runs a compiler."""
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
from string import Formatter
import subprocess

from promptc_types import BUILTIN_ARITY, FLOAT_MAX, INTEGER_RANGES


def _types(integer, real, text, boolean, none, sequence="List<{0}>", mapping="Map<{0}, {1}>",
           optional="Optional<{0}>", pair="Pair<{0}, {1}>", **extra):
    return {
        "integer": integer, "real": real, "text": text, "boolean": boolean,
        "none": none, "List": sequence, "Map": mapping, "Pair": pair, "Optional": optional,
        **extra,
    }


_JS = _types("number", "number", "string", "boolean", "void", "Array<{0}>",
             "Record<{0}, {1}>", "{0} | null", "[{0}, {1}]", View="ReadonlyArray<{0}>")
_GO = _types("int64", "float64", "string", "bool", "void", "[]{0}", "map[{0}]{1}", "*{0}",
             Array="[{1}]{0}", Reference="*{0}", Set="map[{0}]struct{{}}",
             **{name: name for name in INTEGER_RANGES}, float32="float32")
_JAVA = _types("long", "double", "String", "boolean", "void",
               "List<{0}>", "Map<{0}, {1}>", "Optional<{0}>", "Map.Entry<{0}, {1}>",
               int32="int", float32="float", Array="{0}[]")
_CS = _types("long", "double", "string", "bool", "void", "List<{0}>", "Dictionary<{0}, {1}>",
             "{0}?", "({0}, {1})", int32="int", float32="float", Array="{0}[]", Set="HashSet<{0}>")
_C = _types("int64_t", "double", "const char *", "bool", "void", "{0} *", Array="{0}[{1}]",
            **{name: name + "_t" for name in INTEGER_RANGES}, float32="float")
_NODE_RUN = """import url from 'node:url'
const mod = await import(url.pathToFileURL(process.argv[2]).href)
if (typeof mod.main === 'function') await mod.main(...process.argv.slice(3))"""


def _language(name, extension, aliases=(), *, check=(), build=(), run=(), output="{source}",
              adapter="command", types=None, guidance=""):
    return dict(name=name, extension=extension, aliases=list(aliases), adapter=adapter,
                check=list(check), build=list(build), run=list(run), test=[], output=output,
                types=types or {}, guidance=guidance, capabilities=None, protocol="")


_ES = ("Use named ES module exports for the declared API and sibling imports ending in .js. "
       "Keep helpers local. Represent JSON records and maps as objects, tuples and lists as arrays. "
       "If the prompt declares main, export it and let the runner call it.")
_BUILTINS = {
    "python": _language("Python", ".py", ["py"], adapter="driver"),
    "cpp": _language("C++", ".cpp", ["c++", "cxx"], adapter="driver"),
    "rust": _language("Rust", ".rs", ["rs"], adapter="driver"),
    "c": _language("C", ".c", types=_C, check=["cc", "-fsyntax-only", "{source}"],
                   build=["cc", "-c", "{source}", "-o", "{output}"], output="{stem}.o"),
    "assembly": _language("Assembly", ".S", ["asm"], adapter="object"),
    "cuda": _language("CUDA", ".cu", ["cu"], adapter="object"),
    "javascript": _language("JavaScript", ".js", ["js", "mjs"], adapter="node", types=_JS,
                            check=["node", "--check", "{source}"], guidance=_ES,
                            run=["node", "--input-type=module", "-e", _NODE_RUN, "promptc", "{source}"]),
    "typescript": _language("TypeScript", ".ts", ["ts"], adapter="node", types=_JS, guidance=_ES,
                            build=["tsc", "--target", "ES2022", "--module", "ES2022",
                                   "--moduleResolution", "bundler", "--noEmitOnError", "{source}"],
                            output="{stem}.js", run=["node", "--input-type=module", "-e", _NODE_RUN, "promptc", "{output}"]),
    "go": _language("Go", ".go", ["golang"], types=_GO, guidance="Use exported Go identifiers for public names.",
                    build=["go", "build", "-o", "{output}", "{source}"], output="{stem}.bin", run=["{output}"]),
    "java": _language("Java", ".java", types=_JAVA, guidance="Name the top-level class after the file stem.",
                      build=["javac", "-d", "{dir}", "{source}"], output="{stem}.class",
                      run=["java", "-cp", "{dir}", "{stem}"]),
    "csharp": _language("C#", ".cs", ["c#", "cs"], types=_CS,
                        build=["csc", "-target:library", "-out:{output}", "{source}"], output="{stem}.dll"),
    "kotlin": _language("Kotlin", ".kt", ["kt"], types=_types("Long", "Double", "String", "Boolean", "Unit",
                                                           optional="{0}?", int32="Int", float32="Float"),
                        build=["kotlinc", "{source}", "-include-runtime", "-d", "{output}"],
                        output="{stem}.jar", run=["java", "-jar", "{output}"]),
    "scala": _language("Scala", ".scala", types=_types("Long", "Double", "String", "Boolean", "Unit",
                                                        "List[{0}]", "Map[{0}, {1}]", "Option[{0}]", "({0}, {1})"),
                       check=["scalac", "-d", "{dir}", "{source}"], run=["scala", "-cp", "{dir}", "{stem}"]),
    "swift": _language("Swift", ".swift", types=_types("Int", "Double", "String", "Bool", "Void",
                                                       "[{0}]", "[{0}: {1}]", "{0}?", "({0}, {1})"),
                       check=["swiftc", "-typecheck", "{source}"], run=["swift", "{source}"]),
    "dart": _language("Dart", ".dart", types=_types("int", "double", "String", "bool", "void",
                                                   optional="{0}?", pair="({0}, {1})"),
                      check=["dart", "analyze", "{source}"], run=["dart", "{source}"]),
    "ruby": _language("Ruby", ".rb", ["rb"], types=_types("Integer", "Float", "String", "bool", "nil",
                                                          "Array[{0}]", "Hash[{0}, {1}]", "{0}?"),
                      check=["ruby", "-c", "{source}"], run=["ruby", "{source}"]),
    "php": _language("PHP", ".php", types=_types("int", "float", "string", "bool", "void",
                                                 "list<{0}>", "array<{0}, {1}>", "?{0}"),
                     check=["php", "-l", "{source}"], run=["php", "{source}"]),
    "lua": _language("Lua", ".lua", types=_types("integer", "number", "string", "boolean", "nil",
                                                  "{0}[]", "table<{0}, {1}>", "{0}?"),
                     check=["luac", "-p", "{source}"], run=["lua", "{source}"]),
    "perl": _language("Perl", ".pl", ["pl"], types=_types("Int", "Num", "Str", "Bool", "Undef",
                                                         "ArrayRef[{0}]", "HashRef[{1}]", "Maybe[{0}]"),
                      check=["perl", "-c", "{source}"], run=["perl", "{source}"]),
    "r": _language("R", ".R", types=_types("integer", "numeric", "character", "logical", "NULL",
                                           "list({0})", "list({1})"),
                   check=["Rscript", "-e", "parse(file=commandArgs(TRUE)[1])", "{source}"], run=["Rscript", "{source}"]),
    "julia": _language("Julia", ".jl", ["jl"], types=_types("Int64", "Float64", "String", "Bool", "Nothing",
                                                             "Vector{{{0}}}", "Dict{{{0}, {1}}}",
                                                             "Union{{{0}, Nothing}}", "Tuple{{{0}, {1}}}"),
                       check=["julia", "-e", "Meta.parseall(read(ARGS[1], String))", "{source}"], run=["julia", "{source}"]),
    "zig": _language("Zig", ".zig", types=_types("i64", "f64", "[]const u8", "bool", "void",
                                                 "[]{0}", "std.AutoHashMap({0}, {1})", "?{0}",
                                                 Array="[{1}]{0}", int32="i32", float32="f32"),
                     check=["zig", "ast-check", "{source}"], run=["zig", "run", "{source}"]),
    "bash": _language("Bash", ".sh", ["sh", "shell"], check=["bash", "-n", "{source}"], run=["bash", "{source}"]),
    "sql": _language("SQL", ".sql", types=_types("INTEGER", "REAL", "TEXT", "BOOLEAN", "NULL"),
                     check=["sqlfluff", "parse", "--dialect", "sqlite", "{source}"]),
    "html": _language("HTML", ".html", ["htm"], check=["html-validate", "{source}"]),
    "css": _language("CSS", ".css", check=["stylelint", "{source}"]),
    "wgsl": _language("WGSL", ".wgsl", check=["naga", "{source}"],
                      types=_types("i32", "f32", "text", "bool", "void", "array<{0}>",
                                   Array="array<{0}, {1}>", uint32="u32", int32="i32")),
    "wat": _language("WebAssembly", ".wat", ["wasm"], types=_types("i64", "f64", "text", "i32", "void",
                                                                     int32="i32", float32="f32"),
                     build=["wat2wasm", "{source}", "-o", "{output}"], output="{stem}.wasm"),
}
SLUG = {lang["name"]: key for key, lang in _BUILTINS.items()}
TARGETS = {alias: lang["name"] for slug, lang in _BUILTINS.items()
           for alias in [slug, lang["name"].lower(), *lang["aliases"]]}
_COMMANDS = ("check", "build", "run", "test")
_FIELDS = {"source", "output", "dir", "stem", "workspace"}
_OPTION_KEYS = {"guidance", "capabilities", "types", "output", "protocol", *_COMMANDS}


def _template(value, allowed):
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError(f"Invalid language template {value!r}")
    for _, field, spec, conversion in Formatter().parse(value):
        if field is not None and (field not in allowed or spec or conversion):
            raise ValueError(f"Invalid placeholder {{{field}}} in {value!r}")


def _configure(base, values, *, defining=False):
    allowed = _OPTION_KEYS | ({"name", "extension", "aliases"} if defining else set())
    if not isinstance(values, dict) or values.keys() - allowed:
        raise ValueError(f"Invalid settings for {base['slug']}. Expected {sorted(allowed)}")
    item = {**base, **deepcopy(values)}
    if not isinstance(item["name"], str) or not re.fullmatch(r"[A-Za-z][\w+# .-]*", item["name"]):
        raise ValueError(f"Invalid target name {item['name']!r}")
    if not isinstance(item["extension"], str) or not re.fullmatch(r"\.[a-zA-Z0-9_+-]+", item["extension"]):
        raise ValueError(f"Invalid file extension for {item['name']}")
    if item["protocol"] not in ("", "json"):
        raise ValueError("Expected an empty protocol or json")
    if item["protocol"] == "json":
        if item["slug"] == "c" and item["build"] == _BUILTINS["c"]["build"]:
            item.update(build=["cc", "{source}", "-o", "{output}"], output="{stem}.bin",
                        run=item["run"] or ["{output}"])
        if not item["run"] or item["test"]:
            raise ValueError("The json protocol needs a run command and cannot use a separate test command")
    if not isinstance(item["guidance"], str):
        raise ValueError("Expected guidance text")
    for key in ("aliases", "capabilities", *_COMMANDS):
        if key == "capabilities" and item[key] is None:
            continue
        if not isinstance(item[key], list) or any(not isinstance(arg, str) or not arg for arg in item[key]):
            raise ValueError(f"Expected a list of strings for {key}")
    if any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+#.-]*", alias) for alias in item["aliases"]):
        raise ValueError("Expected language aliases without whitespace or paths")
    for key in _COMMANDS:
        for arg in values.get(key, []):
            _template(arg, _FIELDS)
    if "output" in values and item["output"] != "{source}":
        _template(item["output"], {"stem"})
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", item["output"].format(stem="module")):
            raise ValueError("Expected a local output filename")
    if not isinstance(item["types"], dict):
        raise ValueError("Expected a types table")
    for key, fmt in values.get("types", {}).items():
        arity = BUILTIN_ARITY.get(key, 2)
        _template(fmt, {str(i) for i in range(arity)})
    item["types"] = {**base["types"], **item["types"]}
    return item


def profiles(languages=None):
    """Resolve one workspace independently of every other workspace."""
    if languages is not None and not isinstance(languages, dict):
        raise ValueError("Expected a languages table")
    items = {slug: {**deepcopy(data), "slug": slug} for slug, data in _BUILTINS.items()}
    for slug, config in (languages or {}).items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", slug) or slug == "all":
            raise ValueError(f"Invalid language slug {slug!r}")
        base = items.get(slug) or {**_language(slug, ""), "slug": slug}
        if base["adapter"] in ("driver", "object"):
            raise ValueError(f"Use the built-in driver settings for {slug}")
        items[slug] = _configure(base, config, defining=slug not in items)
    names = {}
    for slug, item in items.items():
        for alias in (slug, item["name"], *item["aliases"]):
            alias = alias.lower()
            if alias == "all" or names.setdefault(alias, slug) != slug:
                raise ValueError(f"Ambiguous language alias {alias!r}")
    return {item["name"]: item for item in items.values()}


def profile(target, languages=None, options=None):
    if isinstance(target, str):
        key = target.lower()
        if languages is None and key in TARGETS:
            slug = SLUG[TARGETS[key]]
            item = {**deepcopy(_BUILTINS[slug]), "slug": slug}
            return _configure(item, options) if options is not None else item
        for item in profiles(languages).values():
            if key in (item["slug"], item["name"].lower(), *(a.lower() for a in item["aliases"])):
                return _configure(item, options) if options is not None else item
    raise ValueError(f"No backend for {target!r}. Choose a known target or define it in [languages].")


def spell_type(ref, target):
    """Return idiomatic spellings where available and portable hints otherwise."""
    settings = target if isinstance(target, dict) else profile(target)
    if settings["adapter"] == "driver":
        from promptc import spell_type as native_type
        return native_type(ref, settings["name"])
    name = ref["name"].removeprefix("stl.")
    raw = ref.get("arguments", [])
    types = settings["types"]
    if name == "Tensor":
        result = spell_type(raw[0], settings)
        for _ in raw[1:]:
            result = types.get("List", "List<{0}>").format(result)
        return result
    args = [spell_type(arg, settings) for arg in raw]
    if settings["slug"] == "java" and name != "Array":
        boxed = {"long": "Long", "double": "Double", "boolean": "Boolean", "int": "Integer", "float": "Float"}
        args = [boxed.get(arg, arg) for arg in args]
    if name not in types:
        if name in INTEGER_RANGES:
            name = "integer"
        elif name in FLOAT_MAX:
            name = "real"
        elif name in ("Buffer", "MutableView", "View", "Tuple", "Array"):
            name = "List"
        elif name == "Path":
            name = "text"
    if name in types:
        try:
            return types[name].format(*args)
        except IndexError as exc:
            raise ValueError(f"Missing type arguments for {name}") from exc
    left, right = "[]" if settings["slug"] in ("go", "scala") else "<>"
    return name + (left + ", ".join(args) + right if args else "")


SOURCE_SUFFIXES = {item["extension"].lower() for item in _BUILTINS.values()} | {
    ".h", ".hpp", ".hxx", ".cxx", ".cc", ".cuh", ".asm", ".mjs", ".cjs", ".jsx",
    ".mts", ".cts", ".tsx", ".htm", ".bash", ".kts", ".pm",
}


def describe(settings):
    """Tools on PATH are potential compilers. Do not invoke them during discovery."""
    adapter = settings["adapter"]
    tools = {key: settings[key][0] for key in _COMMANDS if settings[key] and "{" not in settings[key][0]}
    if adapter == "driver":
        tools["build"] = {"python": "python3", "cpp": "c++", "rust": "rustc"}[settings["slug"]]
    if adapter == "object":
        tools["build"] = {"cuda": "nvcc", "assembly": "cc"}[settings["slug"]]
    if adapter == "node" and not settings["test"]:
        tools["test"] = "node"
    missing = sorted({tool for tool in tools.values() if not shutil.which(tool)})
    if settings["protocol"]:
        examples = settings["protocol"]
    elif settings["test"]:
        examples = "command"
    else:
        examples = {"driver": "driver", "object": "driver", "node": "built-in"}.get(adapter, "unconfigured")
    return {**settings, "tools": tools, "missing": missing, "available": bool(tools) and not missing,
            "examples": examples}


def _js_exports(source):
    names = set()
    for match in re.finditer(r"\bexport\s+(?:declare\s+)?(?:async\s+)?"
                             r"(?:function\s*\*?|class|enum|interface|type|const|let|var)\s+(\w+)", source):
        names.add(match[1])
    for block in re.findall(r"\bexport\s*(?:type\s*)?\{([^}]*)\}", source):
        for entry in block.split(","):
            if entry.strip():
                names.add(entry.split()[-1])
    if re.search(r"\bexport\s*(?:default\b|\*)", source):
        raise ValueError("Expected explicit named exports for the public interface")
    return names


def check_source(code, tree, settings, filename="<generated>"):
    """An offline name check. The real toolchain checks syntax during builds."""
    from promptc_api import public_names
    source = code.decode("utf-8") if isinstance(code, bytes) else code
    if not source.strip() or source.lstrip().startswith("```") or "\0" in source:
        raise ValueError(f"{filename}: expected nonempty {settings['name']} source")
    visibility = tree.get("visibility", {})
    expected = {n for n in public_names(tree) if visibility.get(n, "public") != "private"}
    if settings["adapter"] == "node":
        clean = re.sub(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`""",
                       " ", source, flags=re.S)
        names = _js_exports(clean)
        extra = names - expected
        if extra:
            raise ValueError(f"{filename}: undeclared exports {sorted(extra)}")
    elif settings["slug"] in ("html", "css"):
        return
    else:
        names = set(re.findall(r"\b[A-Za-z_]\w*\b", source))
        if settings["slug"] == "go":
            names.update(n[0].lower() + n[1:] for n in list(names))
    if expected - names:
        raise ValueError(f"{filename}: missing {settings['name']} interface names {sorted(expected - names)}")


def _stage(candidate, settings, workspace):
    path = Path(candidate).resolve()
    name = settings["output"]
    output = path if name == "{source}" else path.parent / name.format(stem=path.stem)
    return {"source": str(path), "output": str(output), "dir": str(path.parent),
            "stem": path.stem, "workspace": str(Path(workspace or ".").resolve())}


def _execute(argv, fields, action, *, data=None, args=(), capture=True):
    command = [value.format(**fields) for value in argv] + list(args)
    try:
        return subprocess.run(command, cwd=fields["dir"], input=data, check=True, timeout=120,
                              capture_output=capture, text=True, encoding="utf-8", errors="replace").stdout
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()[-4000:]
        raise ValueError(f"{action}: {command[0]} exited {exc.returncode}. {details}") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"{action}: cannot run {command[0]}: {exc}") from exc


def build(candidate, tree, settings, *, workspace=None):
    """Compile or syntax-check a staged module, returning its primary artifact."""
    fields = _stage(candidate, settings, workspace)
    source = Path(fields["source"])
    output = Path(fields["output"])
    check_source(source.read_bytes(), tree, settings, source.name)
    if not settings["check"] and not settings["build"]:
        raise ValueError(f"{settings['name']} needs a check or build command")
    if settings["adapter"] == "node":
        package = source.parent / "package.json"
        if not package.exists():
            package.write_text('{"type":"module"}\n', encoding="utf-8")
        elif json.loads(package.read_text(encoding="utf-8")).get("type") != "module":
            raise ValueError(f"{package}: expected ES modules")
    if settings["check"]:
        _execute(settings["check"], fields, "check")
    if settings["build"]:
        if output != source:
            output.unlink(missing_ok=True)
        _execute(settings["build"], fields, "build")
    if not output.is_file():
        raise ValueError(f"Missing build output {output}")
    return output


def request(candidate, settings, data, *, workspace=None):
    """Send one JSON request to a previously built program."""
    if not settings["run"]:
        raise ValueError(f"No run command for {settings['name']}")
    return _execute(settings["run"], _stage(candidate, settings, workspace), "run", data=data)


def run(candidate, tree, settings, args=(), *, workspace=None):
    if not settings["run"]:
        raise ValueError(f"No run command for {settings['name']}")
    build(candidate, tree, settings, workspace=workspace)
    _execute(settings["run"], _stage(candidate, settings, workspace), "run", args=args, capture=False)


# Keep the runner independent of the candidate. All prompt values travel as JSON.
_NODE_EXAMPLES = r"""
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
const tree = JSON.parse(readFileSync(0, 'utf8'))
const mod = await import(pathToFileURL(process.argv[2]).href)
let passed = 0

async function invoke(receiver, name, fn, args) {
    const before = structuredClone(args)
    const saved = [process.stdout.write, process.stderr.write, process.stdin.read]
    if (fn.pure) {
        const blocked = () => { throw new Error('pure function attempted console I/O') }
        process.stdout.write = process.stderr.write = process.stdin.read = blocked
    }
    let result
    try {
        result = await receiver[name](...args)
    } finally {
        if (fn.pure) [process.stdout.write, process.stderr.write, process.stdin.read] = saved
    }
    Object.keys(fn.inputs).forEach((key, i) => {
        if (fn.pure || fn.ownership?.[key] === 'borrow')
            assert.deepStrictEqual(args[i], before[i], 'modified borrowed parameter ' + key)
    })
    return result === undefined ? null : result
}

for (const group of ['functions', 'classes']) {
    for (const [name, fn] of Object.entries(tree[group] ?? {})) {
        for (const [index, {given, expect}] of (fn.examples ?? []).entries()) {
            try {
                if (group === 'classes') {
                    const instance = new mod[name]()
                    const results = []
                    for (const [method, ...args] of given.calls)
                        results.push(await invoke(instance, method, fn.methods[method], args))
                    assert.deepStrictEqual(results, expect.results)
                } else {
                    const keys = Object.keys(fn.inputs)
                    const defaults = tree.defaults?.[name] ?? {}
                    const flat = keys.length === 1 && !(keys[0] in given) &&
                        (Object.keys(given).length > 0 || !(keys[0] in defaults))
                    const values = structuredClone(flat ? {[keys[0]]: given} : {...defaults, ...given})
                    const args = keys.map(key => values[key])
                    const result = await invoke(mod, name, fn, args)
                    for (const [path, wanted] of Object.entries(expect)) {
                        const after = path.startsWith('after.')
                        const fields = after ? path.slice(6) : path
                        const actual = path === 'result' ? result :
                            fields.split('.').reduce((obj, part) => obj[part], after ? values : result)
                        assert.deepStrictEqual(actual, wanted)
                    }
                }
                ++passed
            } catch (error) {
                throw new Error(name + ' example ' + (index + 1) + ': ' + error.message)
            }
        }
    }
}
process.stdout.write(JSON.stringify({passed}))
"""


def test(candidate, tree, settings, *, workspace=None):
    """Run all examples, including class sequences. A partial report is a failure."""
    count = sum(len(decl.get("examples", ())) for group in ("functions", "classes")
                for decl in tree.get(group, {}).values())
    fields = _stage(candidate, settings, workspace)
    argv = settings["test"]
    if not argv and settings["adapter"] == "node":
        argv = ["node", "--input-type=module", "-e", "{runner}", "promptc", "{output}"]
        fields["runner"] = _NODE_EXAMPLES
    if not argv and count:
        raise ValueError(f"{settings['name']}: {count} untested examples. Configure a test command")
    if settings["check"] or settings["build"] or not argv:
        build(candidate, tree, settings, workspace=workspace)
    else:
        check_source(Path(candidate).read_bytes(), tree, settings, Path(candidate).name)
    if not argv:
        print(f"Checked {Path(candidate).name}. No executable examples.")
        return
    report = _execute(argv, fields, "test", data=json.dumps(tree))
    try:
        body = json.loads(report)
    except json.JSONDecodeError as exc:
        raise ValueError('Expected an example runner report such as {"passed": 1}') from exc
    if not isinstance(body, dict) or type(body.get("passed")) is not int or body["passed"] != count:
        raise ValueError(f"Expected {count} passed examples, got {body!r}")
    print(f"Passed {count} examples for {Path(candidate).name}")
