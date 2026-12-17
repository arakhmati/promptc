import json
import sys
from typing import TypedDict


class _Found[Value](TypedDict):
    Found: Value


class _Missing(TypedDict):
    Missing: None


type Lookup[Value] = _Found[Value] | _Missing


def lookup(values: list[int], index: int) -> Lookup[int]:
    if 0 <= index < len(values):
        return {"Found": values[index]}
    return {"Missing": None}


def main() -> None:
    text, index = sys.argv[1:]
    values = [int(item) for item in text.split(",")] if text else []
    print(json.dumps(lookup(values, int(index))))


if __name__ == "__main__":
    main()
