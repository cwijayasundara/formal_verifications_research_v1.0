import os
import unittest

from prooflab.fuzz import run_boundary_fuzz


class FuzzBoundaryTests(unittest.TestCase):
    def test_bounded_boundary_fuzz_clean(self):
        iterations = int(os.environ.get("FUZZ_ITERATIONS", "2000"))
        r = run_boundary_fuzz(1, iterations)
        self.assertEqual(r.iterations, iterations)
        self.assertEqual(r.failures, [])

    def test_fuzzer_deterministic(self):
        a = run_boundary_fuzz(7, 300)
        b = run_boundary_fuzz(7, 300)
        self.assertEqual(a.seed, b.seed)
        self.assertEqual(a.iterations, b.iterations)
        self.assertEqual(a.failures, b.failures)
