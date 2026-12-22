import os
import unittest

from prooflab.dst import run_seed, run_sweep


class DstTests(unittest.TestCase):
    def test_same_seed_replays_identically(self):
        a = run_seed(42, 200)
        b = run_seed(42, 200)
        self.assertEqual(a.seed, 42)
        self.assertEqual(a.steps, 200)
        self.assertEqual(a.trace_hash, b.trace_hash)
        self.assertEqual(a.final_digest, b.final_digest)
        self.assertEqual(a.write_failures, b.write_failures)
        self.assertEqual(a.reloads, b.reloads)
        self.assertEqual(a.violations, [])

    def test_sweep_uses_env_budget_and_exercises_faults(self):
        seeds = int(os.environ.get("DST_SWEEP", "200"))
        steps = int(os.environ.get("DST_STEPS", "100"))
        r = run_sweep(0, seeds, steps)
        self.assertEqual(r.seeds, seeds)
        self.assertEqual(r.violations, [])
        self.assertGreater(r.write_failures, 0)
        self.assertGreater(r.reloads, 0)

    def test_different_seeds_diverge(self):
        a = run_seed(1, 100)
        b = run_seed(2, 100)
        self.assertTrue(a.trace_hash != b.trace_hash or a.final_digest != b.final_digest)
