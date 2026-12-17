from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar


class _Ordered(Protocol):
    def __lt__(self, other: Any, /) -> bool: ...


Key = TypeVar("Key", bound=_Ordered)
Value = TypeVar("Value")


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
