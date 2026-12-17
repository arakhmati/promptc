from dataclasses import dataclass, field
import sys

from stl import BinarySearchTree, Queue


@dataclass
class Scheduler:
    pending: BinarySearchTree[int, Queue[str]] = field(default_factory=BinarySearchTree)


def schedule(jobs: list[tuple[int, str]]) -> list[str]:
    scheduler = Scheduler()
    for priority, name in jobs:
        queue = scheduler.pending.remove(priority) or Queue()
        queue.enqueue(name)
        scheduler.pending.insert(priority, queue)
    return [name for _, queue in scheduler.pending.items() for name in queue.items()]


def main():
    args = iter(sys.argv[1:])
    jobs = [(int(priority), name) for priority, name in zip(args, args, strict=True)]
    for name in schedule(jobs):
        print(name)


if __name__ == "__main__":
    main()
