"""Additional type and ordering checks for the Python collections."""

import sys
import unittest
from pathlib import Path

module = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and sys.argv[1].endswith("stl.py") else Path(__file__)
sys.path.insert(0, str(module.resolve().parent))
from stl import BinarySearchTree, Deque, LinkedList, Queue, Stack


class CollectionsTests(unittest.TestCase):
    def test_sequences_and_snapshots(self):
        links = LinkedList[str]()
        stack = Stack[str]()
        queue = Queue[str]()
        for word in ("first", "second"):
            links.push_front(word)
            stack.push(word)
            queue.enqueue(word)
        self.assertEqual([links.size(), stack.size(), queue.size()], [2] * 3)
        self.assertEqual([links.front(), stack.top(), queue.front()], ["second", "second", "first"])
        self.assertEqual(links.items(), stack.items())
        self.assertEqual(links.items(), ["second", "first"])
        snapshot = queue.items()
        self.assertEqual([links.pop_front(), stack.pop(), queue.dequeue()], ["second", "second", "first"])
        self.assertEqual(snapshot, ["first", "second"])
        self.assertEqual(queue.items(), ["second"])

    def test_nested_types_and_both_ends(self):
        ends = Deque[int]()
        ends.push_back(3)
        ends.push_front(2)
        self.assertEqual((ends.front(), ends.back(), ends.size()), (2, 3, 2))
        tree = BinarySearchTree[str, Deque[int]]()
        tree.insert("work", ends)
        self.assertEqual(tree.get("work").items(), [2, 3])
        stored = tree.remove("work")
        self.assertEqual([stored.pop_back(), stored.pop_front(), stored.pop_front()], [3, 2, None])

    def test_ordered_map_against_dict(self):
        tree = BinarySearchTree[int, str]()
        model = {}
        # Root with two children, a deep successor with a right child, and a duplicate.
        for key in (8, 3, 14, 10, 11, 17, 3):
            tree.insert(key, str(key))
            model[key] = str(key)
        self.assertEqual(tree.remove(8), model.pop(8))
        self.assertEqual(tree.items(), sorted(model.items()))
        seed = 7
        for i in range(500):
            seed = (seed * 109 + 89) % 65536
            key = seed % 41
            if i % 3 == 0:
                self.assertEqual(tree.remove(key), model.pop(key, None))
            else:
                tree.insert(key, str(i))
                model[key] = str(i)
            self.assertEqual(tree.get(key), model.get(key))
            self.assertEqual(tree.size(), len(model))
            self.assertEqual(tree.items(), sorted(model.items()))


if __name__ == "__main__":
    unittest.main()
