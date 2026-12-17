"""One engine request per process, using the instance's battle library."""
import json
import sys
import battle


def main():
    steps, count, *words = map(int, sys.stdin.buffer.read().split())
    split = 3 * count
    print(json.dumps(battle.advance(words[split:], words[:split], steps), separators=(",", ":")))


if __name__ == "__main__":
    main()
