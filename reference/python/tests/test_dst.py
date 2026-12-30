import os
import unittest
from unittest import mock

from prooflab.dst import run_seed, run_sweep
from tests import seeds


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
        count = int(os.environ.get("DST_SWEEP", "200"))
        steps = int(os.environ.get("DST_STEPS", "100"))
        start = seeds.announce("DST_START", seeds.dst_start())
        r = run_sweep(start, count, steps)
        self.assertEqual(r.seeds, count)
        self.assertEqual(r.violations, [])
        self.assertGreater(r.write_failures, 0)
        self.assertGreater(r.reloads, 0)

    def test_start_seed_comes_from_the_environment(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("DST_START", None)
            self.assertEqual(seeds.dst_start(), 0)
            default_hash = run_seed(seeds.dst_start(), 100).trace_hash
            os.environ["DST_START"] = "9"
            self.assertEqual(seeds.dst_start(), 9)
            self.assertNotEqual(run_seed(seeds.dst_start(), 100).trace_hash, default_hash)

    def test_different_seeds_diverge(self):
        a = run_seed(1, 100)
        b = run_seed(2, 100)
        self.assertTrue(a.trace_hash != b.trace_hash or a.final_digest != b.final_digest)
