# Roadmap

The next priorities are proposals. Each should ship with a prompt,
an example and a regression check.

- **Review changes more easily.** Show the specific contract, dependency
  or toolchain input that invalidated a snapshot, with a suggested command
  to verify the change.
- **Make measurements easier to compare.** Record machine and toolchain
  details alongside timing samples. Highlight differences in workload
  and correctness checks before comparing medians across runs.
- **Expand portability checks.** Exercise more language profiles and
  browser engines on clean runners. Report which targets actually ran
  and which still require local hardware.

To propose a change, open an issue with a small input, the behavior you
see and the result you would expect.
