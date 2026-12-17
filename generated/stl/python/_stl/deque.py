from __future__ import annotations

from collections import deque
from typing import Generic, TypeVar

Element = TypeVar("Element")


class Deque(Generic[Element]):
    def __init__(self) -> None:
        self._data: deque[Element] = deque()

    def push_front(self, value: Element) -> None:
        self._data.appendleft(value)

    def push_back(self, value: Element) -> None:
        self._data.append(value)

    def pop_front(self) -> Element | None:
        return self._data.popleft() if self._data else None

    def pop_back(self) -> Element | None:
        return self._data.pop() if self._data else None

    def front(self) -> Element | None:
        return self._data[0] if self._data else None

    def back(self) -> Element | None:
        return self._data[-1] if self._data else None

    def size(self) -> int:
        return len(self._data)

    def items(self) -> list[Element]:
        return list(self._data)
