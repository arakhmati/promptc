"""Run ECS examples from the parsed prompt against either native test binary."""

import json
import subprocess
import sys


def run(*args):
    return subprocess.check_output([sys.argv[1], *map(str, args)], text=True, timeout=10)


def evaluate(function, given):
    if function == "create_ecdb":
        return {"next_id": int(run(function))}
    if function == "add_entity":
        start = given["ecdb"].get("next_id", 0)
        components = [("i" if isinstance(c, int) else "s") + str(c) for c in given["components"]]
        entity, next_id = map(int, run(function, start, *components).split())
        return {"entity.unique_id": entity, "ecdb.next_id": next_id}
    if function in ("create_systems", "add_system"):
        # Numeric tokens preserve equality without imposing a text format on system names.
        names, args = [], []
        if function == "add_system":
            groups = given["systems"].get("groups", [])
            for priority, group in [*groups, [given["priority"], [given["system"]]]]:
                for name in group:
                    if name not in names:
                        names.append(name)
                    args.extend((priority, names.index(name)))
        groups = []
        for line in run(function, *args).splitlines():
            priority, *tokens = map(int, line.split())
            groups.append([priority, [names[i] for i in tokens]])
        return {"groups": groups}
    raise ValueError(f"Unknown ECS example {function}")


if __name__ == "__main__":
    count = 0
    for name, function in json.load(sys.stdin)["functions"].items():
        for example in function["examples"]:
            result = evaluate(name, example["given"])
            for field, expected in example["expect"].items():
                if result[field] != expected:
                    raise AssertionError(f"{name}: expected {field}={expected!r}, got {result[field]!r}")
            count += 1
    run()  # independent checks for snapshots, queries, simultaneous planning and movement
    print(f"Passed {count} ECS examples and native engine checks.")
