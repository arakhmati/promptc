from __future__ import annotations

from collections import deque
from typing import Generic, TypeVar

Element = TypeVar("Element")


class Queue(Generic[Element]):
    def __init__(self) -> None:
        self._queue = deque[Element]()

    def enqueue(self, value: Element) -> None:
        self._queue.append(value)

    def dequeue(self) -> Element | None:
        return self._queue.popleft() if self._queue else None

    def front(self) -> Element | None:
        return self._queue[0] if self._queue else None

    def size(self) -> int:
        return len(self._queue)

    def items(self) -> list[Element]:
        return list(self._queue)
