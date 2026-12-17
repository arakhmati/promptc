import sys

import vectors


def squared_distance(left: list[int], right: list[int]) -> int:
    return vectors.dot(left, left) + vectors.dot(right, right) - 2 * vectors.dot(left, right)


def _parse_vector(text: str) -> list[int]:
    return [int(item) for item in text.split(",")] if text else []


def main() -> None:
    left, right = sys.argv[1:]
    print(squared_distance(_parse_vector(left), _parse_vector(right)))


if __name__ == "__main__":
    main()
