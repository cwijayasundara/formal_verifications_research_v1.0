import json
import pathlib
import random
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT.parents[1] / "plugins/formal-verification/runtime")]
from boundary import checkout, parse_percent, parse_prices  # noqa: E402
from cart import amount_due, apply_coupon, shipping_fee, subtotal  # noqa: E402

CASES = json.loads((ROOT / "tests/cases.json").read_text())


class CartTests(unittest.TestCase):
    def test_subtotal_matches_sum(self):
        rng = random.Random(7)
        for _ in range(500):
            prices = [rng.randrange(10_000) for _ in range(rng.randrange(20))]
            self.assertEqual(subtotal(prices), sum(prices))

    def test_coupon_boundaries(self):
        self.assertEqual([apply_coupon(101, p) for p in (0, 10, 100)], [101, 90, 0])

    def test_shipping_boundaries(self):
        self.assertEqual([shipping_fee(t) for t in (4999, 5000, 5001)], [500, 0, 0])

    def test_amount_due_uses_the_discounted_total_for_shipping(self):
        self.assertEqual([amount_due(p, 10) for p in ([5555], [5500], [5556], [])], [5499, 5450, 5000, 0])

    def test_boundary_accepts_only_whole_prices_in_range(self):
        for raw in CASES["prices"]["accept"]:
            self.assertEqual(parse_prices(raw), json.loads(raw), raw)
        for raw in CASES["prices"]["refuse"]:
            self.assertIsNone(parse_prices(raw), raw)
        self.assertEqual(len(parse_prices(json.dumps([1] * 1_000))), 1_000)
        self.assertIsNone(parse_prices(json.dumps([1] * 1_001)))

    def test_boundary_accepts_only_whole_percents(self):
        for raw in CASES["percent"]["accept"]:
            self.assertEqual(parse_percent(raw), json.loads(raw), raw)
        for raw in CASES["percent"]["refuse"]:
            self.assertIsNone(parse_percent(raw), raw)

    def test_both_languages_give_the_same_answer(self):
        rng = random.Random(11)
        requests = [[p, "10"] for group in CASES["prices"].values() for p in group]
        requests += [["[5555]", p] for group in CASES["percent"].values() for p in group]
        for _ in range(2_000):
            top = rng.choice([100, 6_000, 100_000_000])
            prices = [rng.randrange(top + 1) for _ in range(rng.choice([0, 1, 3, 40]))]
            requests.append([json.dumps(prices), str(rng.randrange(101))])
        requests.append([json.dumps([100_000_000] * 1_000), "0"])
        out = subprocess.run(["node", str(ROOT / "tests/checkout-cli.ts")], input=json.dumps(requests),
                             capture_output=True, text=True, check=True, timeout=60).stdout
        self.assertEqual(json.loads(out), [checkout(*r) for r in requests])


if __name__ == "__main__":
    unittest.main()