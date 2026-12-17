"""Generic containers for promptc. items() returns a fresh list in removal or key order."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar


class _Ordered(Protocol):
    def __lt__(self, other: Any, /) -> bool: ...


Element = TypeVar("Element")
Key = TypeVar("Key", bound=_Ordered)
Value = TypeVar("Value")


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


class Queue(Generic[Element]):
    def __init__(self) -> None:
        self._queue = Deque[Element]()

    def enqueue(self, value: Element) -> None:
        self._queue.push_back(value)

    def dequeue(self) -> Element | None:
        return self._queue.pop_front()

    def front(self) -> Element | None:
        return self._queue.front()

    def size(self) -> int:
        return self._queue.size()

    def items(self) -> list[Element]:
        return self._queue.items()


@dataclass(slots=True)
class _Node(Generic[Key, Value]):
    key: Key
    value: Value
    left: _Node[Key, Value] | None = None
    right: _Node[Key, Value] | None = None


class BinarySearchTree(Generic[Key, Value]):
    """An unbalanced ordered map. All operations are iterative, even for sorted input."""

    def __init__(self) -> None:
        self._root: _Node[Key, Value] | None = None
        self._size = 0

    def _find(self, key: Key) -> tuple[_Node[Key, Value] | None, _Node[Key, Value] | None]:
        parent = None
        node = self._root
        while node is not None:
            if key < node.key:
                parent, node = node, node.left
            elif node.key < key:
                parent, node = node, node.right
            else:
                break
        return parent, node

    def insert(self, key: Key, value: Value) -> None:
        parent, node = self._find(key)
        if node is not None:
            node.value = value
            return
        new_node = _Node(key, value)
        if parent is None:
            self._root = new_node
        elif key < parent.key:
            parent.left = new_node
        else:
            parent.right = new_node
        self._size += 1

    def get(self, key: Key) -> Value | None:
        _, node = self._find(key)
        return None if node is None else node.value

    def remove(self, key: Key) -> Value | None:
        parent, node = self._find(key)
        if node is None:
            return None
        result = node.value
        if node.left is not None and node.right is not None:
            # Move the successor's entry here, then unlink its old node.
            successor_parent, successor = node, node.right
            while successor.left is not None:
                successor_parent, successor = successor, successor.left
            node.key, node.value = successor.key, successor.value
            parent, node = successor_parent, successor

        child = node.left if node.left is not None else node.right
        if parent is None:
            self._root = child
        elif parent.left is node:
            parent.left = child
        else:
            parent.right = child
        self._size -= 1
        return result

    def size(self) -> int:
        return self._size

    def items(self) -> list[tuple[Key, Value]]:
        result = []
        path: list[_Node[Key, Value]] = []
        node = self._root
        while node is not None or path:
            while node is not None:
                path.append(node)
                node = node.left
            node = path.pop()
            result.append((node.key, node.value))
            node = node.right
        return result
