from dataclasses import dataclass
from itertools import pairwise


@dataclass(frozen=True)
class Metrics:
    minimum: int
    maximum: int
    variation: int
    energy: int


def analyze(samples: list[int]) -> Metrics:
    if not samples:
        return Metrics(0, 0, 0, 0)
    if len(samples) > 2**31 - 1 or any(not -32768 <= s <= 32767 for s in samples):
        raise ValueError("Expected a channel of signed 16-bit PCM samples")
    return Metrics(
        min(samples),
        max(samples),
        sum(abs(b - a) for a, b in pairwise(samples)),
        sum(s * s for s in samples),
    )
