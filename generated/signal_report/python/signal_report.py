import sys

import signal_ops


def report(samples: list[int]) -> str:
    metrics = signal_ops.analyze(samples=samples)
    return (f"min={metrics.minimum} max={metrics.maximum} "
            f"variation={metrics.variation} energy={metrics.energy}")


def main() -> None:
    print(report([int(arg) for arg in sys.argv[1:]]))


if __name__ == "__main__":
    main()
