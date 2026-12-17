from __future__ import annotations

from typing import Generic, TypeVar

Element = TypeVar("Element")


class Stack(Generic[Element]):
    def __init__(self) -> None:
        self._stack: list[Element] = []

    def push(self, value: Element) -> None:
        self._stack.append(value)

    def pop(self) -> Element | None:
        return self._stack.pop() if self._stack else None

    def top(self) -> Element | None:
        return self._stack[-1] if self._stack else None

    def size(self) -> int:
        return len(self._stack)

    def items(self) -> list[Element]:
        return self._stack[::-1]
