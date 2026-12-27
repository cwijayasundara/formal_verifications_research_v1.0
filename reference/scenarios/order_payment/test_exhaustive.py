"""Both services in every state reachable within the fault budgets in system.State."""
import unittest

from system import describe, explore


class Exhaustive(unittest.TestCase):
    def test_invariant_holds_in_every_reachable_state(self):
        problem, trace, states = explore()
        if problem:
            self.fail(describe(problem, trace))

        # Guard against a search that passes because it never got anywhere.
        outcomes = {(s.order.status, s.payment.status) for s in states}
        for outcome in (
            ("confirmed", "captured"),
            ("cancelled", "refunded"),
            ("cancelled", "voided"),
        ):
            self.assertIn(outcome, outcomes)
        print(f"explored {len(states)} states")


if __name__ == "__main__":
    unittest.main()
