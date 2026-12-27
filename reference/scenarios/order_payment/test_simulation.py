"""Both services under random reordering, duplication and crashes. Seeds are fixed."""
import unittest

from system import describe, simulate

SEEDS = range(500)


class Simulation(unittest.TestCase):
    def test_invariant_holds_on_every_seed(self):
        for seed in SEEDS:
            problem, trace = simulate(seed)
            if problem:
                self.fail(f"{describe(problem, trace)} (seed {seed})")


if __name__ == "__main__":
    unittest.main()
