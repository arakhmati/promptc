def dot(left: list[int], right: list[int]) -> int:
    return sum(x * y for x, y in zip(left, right, strict=True))


def add(left: list[int], right: list[int]) -> list[int]:
    return [x + y for x, y in zip(left, right, strict=True)]
