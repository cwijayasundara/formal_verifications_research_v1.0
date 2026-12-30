import os
import unittest

from prooflab.fuzz import run_boundary_fuzz, sample_inputs
from prooflab.rng import FNV_INIT, fnv1a64_update

# Also asserted by the Rust and TypeScript fuzz tests.
EXPECTED_DIGEST = 17890606705701469062


def fnv1a_64(data: bytes) -> int:
    return fnv1a64_update(FNV_INIT, data)


class FuzzBoundaryTests(unittest.TestCase):
    def test_bounded_boundary_fuzz_clean(self):
        iterations = int(os.environ.get("FUZZ_ITERATIONS", "2000"))
        r = run_boundary_fuzz(1, iterations)
        self.assertEqual(r.iterations, iterations)
        self.assertEqual(r.failures, [])

    def test_inputs_reach_every_branch_of_the_normalizer(self):
        inputs = sample_inputs(1, 2000)
        self.assertTrue(any("a" in s for s in inputs) and any("z" in s for s in inputs))
        self.assertTrue(any(s != s.strip() for s in inputs))
        self.assertTrue(any(s.endswith("\n") for s in inputs))
        self.assertTrue(any(not s.isascii() for s in inputs))

    def test_inputs_are_the_same_in_every_language(self):
        text = "\x00".join(sample_inputs(1, 2000))
        self.assertEqual(fnv1a_64(text.encode()), EXPECTED_DIGEST)

    def test_fuzzer_deterministic(self):
        a = run_boundary_fuzz(7, 300)
        b = run_boundary_fuzz(7, 300)
        self.assertEqual(a.seed, b.seed)
        self.assertEqual(a.iterations, b.iterations)
        self.assertEqual(a.failures, b.failures)
