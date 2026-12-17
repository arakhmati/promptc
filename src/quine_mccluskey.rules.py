"""Offline reference checks. Run python -I src/quine_mccluskey.rules.py generated/quine_mccluskey/python/quine_mccluskey.py."""

import importlib.util
import sys
from functools import lru_cache
from itertools import combinations, product
from random import Random
from string import ascii_uppercase


@lru_cache(None)
def universe(width):
    """Enumerate masks and their truth-table rows directly, without tabulation."""
    rows = [format(i, f"0{width}b") for i in range(1 << width)]
    return {
        mask: frozenset(
            i for i, row in enumerate(rows)
            if all(m == "-" or m == bit for m, bit in zip(mask, row))
        )
        for mask in map("".join, product("-01", repeat=width))
    }


def expected(width, ones, dont_cares):
    """Use containment for primality and exhaustive search for the optimal cover."""
    allowed = ones | dont_cares
    useful = {mask: hits for mask, hits in universe(width).items()
              if hits <= allowed and hits & ones}
    primes = tuple(mask for mask, hits in useful.items()
                   if not any(hits < other for other in useful.values()))
    essentials = tuple(
        mask for mask in primes
        if (ones & useful[mask]).difference(*(useful[m] for m in primes if m != mask))
    )

    def cost(terms):
        return sum(width - mask.count("-") for mask in terms), terms

    for size in range(len(primes) + 1):
        covers = (terms for terms in combinations(primes, size)
                  if ones <= set().union(*(useful[m] for m in terms)))
        best = min(covers, key=cost, default=None)
        if best is not None:
            return primes, essentials, best
    raise AssertionError("Every truth table admits a cover")


def expression(terms):
    # The exhaustive checks use only A through D. Test X26 and X27 separately.
    products = []
    for mask in terms:
        literals = [name if bit == "1" else name + "'"
                    for name, bit in zip(ascii_uppercase, mask) if bit != "-"]
        if not literals:
            return "1"
        products.append("".join(literals))
    return " + ".join(products) or "0"


def compare(case, field, actual, wanted):
    if actual != wanted:
        raise AssertionError(f"{case!r}, {field}: expected {wanted!r}, got {actual!r}")


def check(module, width, ones, dont_cares):
    problem = module.Problem(width, tuple(sorted(ones)), tuple(sorted(dont_cares)))
    primes, essentials, terms = expected(width, set(ones), set(dont_cares))
    compare(problem, "prime_implicants", module.prime_implicants(problem), primes)
    result = module.minimize(problem)
    compare(problem, "primes", result.primes, primes)
    compare(problem, "essentials", result.essentials, essentials)
    compare(problem, "terms", result.terms, terms)
    compare(problem, "expression", result.expression, expression(terms))


def check_examples(module):
    for terms, text in [
        ((), "0"),
        (("---",), "1"),
        (("1--", "---", "--0"), "1"),
        (("1-0", "-01", "01-"), "AC' + B'C + A'B"),
        (("-" * 25 + "101",), "ZX26'X27"),
    ]:
        compare(terms, "format_sop", module.format_sop(terms), text)

    # Two three-term covers tie on literals. The smaller mask tuple wins.
    cycle = module.Problem(3, (1, 2, 3, 4, 5, 6))
    result = module.minimize(cycle)
    compare(cycle, "essentials", result.essentials, ())
    compare(cycle, "terms", result.terms, ("-01", "01-", "1-0"))
    compare(cycle, "expression", result.expression, "B'C + A'B + AC'")


def four_variable_cases():
    yield (), ()
    yield (), range(16)
    yield range(16), ()
    yield (7,), set(range(16)) - {7}
    yield (1, 2, 4, 7, 8, 11, 13, 14), ()
    yield (0, 1, 2, 5, 6, 7, 8, 9, 10, 14), (3, 11, 15)
    # Taking the first two largest masks leaves two isolated required rows.
    yield (0, 1, 2, 5, 6, 7, 11), ()
    # The lexically earlier -100 costs one more literal than 0-0-.
    yield (0, 1, 2, 3, 4), (5, 12)
    rng = Random(20261216)
    for _ in range(512):
        yield decode(rng.choices(range(3), k=16))


def decode(table):
    return ({i for i, entry in enumerate(table) if entry == 1},
            {i for i, entry in enumerate(table) if entry == 2})


def main(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("qm_candidate", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    check_examples(module)
    total = 0
    for width in range(1, 4):
        for table in product(range(3), repeat=1 << width):
            check(module, width, *decode(table))
            total += 1
    for ones, dont_cares in four_variable_cases():
        check(module, 4, ones, dont_cares)
        total += 1
    print(f"Passed {total:,} minimization cases and formatting checks.")


if __name__ == "__main__":
    main(sys.argv[1])
