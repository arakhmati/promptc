"""Quine-McCluskey minimization. Maintained source: quine_mccluskey.prompt."""

import argparse
from dataclasses import dataclass
from functools import cache
from string import ascii_uppercase


@dataclass(frozen=True)
class Problem:
    width: int
    ones: tuple[int, ...]
    dont_cares: tuple[int, ...] = ()


@dataclass(frozen=True)
class Solution:
    primes: tuple[str, ...]
    essentials: tuple[str, ...]
    terms: tuple[str, ...]
    expression: str

    @property
    def term_count(self) -> int:
        return len(self.terms)

    @property
    def literal_count(self) -> int:
        return sum(len(mask) - mask.count("-") for mask in self.terms)


def prime_implicants(problem: Problem) -> tuple[str, ...]:
    """Tabulate every possible merge, remembering which cubes contain a one."""
    ones = set(problem.ones)
    if not ones:
        return ()
    allowed = ones.union(problem.dont_cares)
    if len(allowed) == 1 << problem.width:
        return ("-" * problem.width,)

    layer = {f"{row:0{problem.width}b}": row in ones for row in allowed}
    primes = set()
    while layer:
        combined = set()
        next_layer = {}
        for mask, useful in layer.items():
            # Look up the 1-neighbor of each 0. This visits each pair once.
            for i, bit in enumerate(mask):
                if bit != "0":
                    continue
                other = mask[:i] + "1" + mask[i + 1:]
                if other not in layer:
                    continue
                combined.update((mask, other))
                merged = mask[:i] + "-" + mask[i + 1:]
                next_layer[merged] = useful or layer[other]
        primes.update(m for m in layer if layer[m] and m not in combined)
        layer = next_layer
    return tuple(sorted(primes))


def _chart(primes, ones):
    """Bit i of a row represents coverage of the i-th required minterm."""
    covered = {}
    columns = [[] for _ in ones]
    for mask in primes:
        fixed = int("".join("0" if b == "-" else "1" for b in mask), 2)
        value = int(mask.replace("-", "0"), 2)
        bits = 0
        for i, minterm in enumerate(ones):
            if minterm & fixed == value:
                bits |= 1 << i
                columns[i].append(mask)
        covered[mask] = bits
    return covered, columns


def _minimum_cover(covered, columns):
    essentials = tuple(sorted({col[0] for col in columns if len(col) == 1}))
    remaining = (1 << len(columns)) - 1
    for mask in essentials:
        remaining &= ~covered[mask]

    # Every solution must pick a row for the chosen column. Branch on the
    # least flexible column first, but compare every option by the full cost.
    order = sorted(range(len(columns)), key=lambda i: len(columns[i]))
    literals = {m: len(m) - m.count("-") for m in covered}

    @cache
    def best(uncovered):
        if not uncovered:
            return 0, 0, ()
        pivot = next(i for i in order if uncovered & (1 << i))
        candidates = []
        for mask in columns[pivot]:
            size, cost, suffix = best(uncovered & ~covered[mask])
            terms = tuple(sorted((*suffix, mask)))
            candidates.append((size + 1, cost + literals[mask], terms))
        return min(candidates)

    extra = best(remaining)[2]
    return essentials, tuple(sorted(essentials + extra))


def minimize(problem: Problem) -> Solution:
    """Return the chart summary and one canonical minimum sum of products."""
    primes = prime_implicants(problem)
    covered, columns = _chart(primes, sorted(set(problem.ones)))
    essentials, terms = _minimum_cover(covered, columns)
    return Solution(primes, essentials, terms, format_sop(terms))


def format_sop(terms: tuple[str, ...]) -> str:
    products = []
    for mask in terms:
        literals = []
        for i, bit in enumerate(mask):
            if bit == "-":
                continue
            name = ascii_uppercase[i] if i < 26 else f"X{i}"
            literals.append(name + ("'" if bit == "0" else ""))
        if not literals:
            return "1"
        products.append("".join(literals))
    return " + ".join(products) or "0"


def main() -> None:
    cli = argparse.ArgumentParser(description="Find a minimum Boolean sum of products.")
    cli.add_argument("width", type=int, help="number of variables, A first (MSB)")
    cli.add_argument("--ones", type=int, nargs="*", default=[], help="required minterms")
    cli.add_argument("--dc", type=int, nargs="*", default=[], help="don't-care minterms")
    cli.add_argument("--details", action="store_true", help="show the masks in the cover")
    args = cli.parse_args()
    result = minimize(Problem(args.width, tuple(args.ones), tuple(args.dc)))
    print(result.expression)
    if args.details:
        for label, masks in (("Primes", result.primes), ("Essentials", result.essentials),
                             ("Selected", result.terms)):
            print(f"{label}: {', '.join(masks) or '(none)'}")


if __name__ == "__main__":
    main()
