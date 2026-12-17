from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

Element = TypeVar("Element")


@dataclass(slots=True)
class _Link(Generic[Element]):
    value: Element
    next: _Link[Element] | None


class LinkedList(Generic[Element]):
    def __init__(self) -> None:
        self._head: _Link[Element] | None = None
        self._size = 0

    def push_front(self, value: Element) -> None:
        self._head = _Link(value, self._head)
        self._size += 1

    def pop_front(self) -> Element | None:
        node = self._head
        if node is None:
            return None
        self._head = node.next
        self._size -= 1
        return node.value

    def front(self) -> Element | None:
        return None if self._head is None else self._head.value

    def size(self) -> int:
        return self._size

    def items(self) -> list[Element]:
        result = []
        node = self._head
        while node is not None:
            result.append(node.value)
            node = node.next
        return result
