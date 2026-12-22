import json
import unittest
from pathlib import Path

from prooflab.auth import Role, Token, TokenState

TRACES_FILE = Path(__file__).resolve().parents[2] / "verification" / "tla" / "traces.json"


class TraceReplayTests(unittest.TestCase):
    def test_replays_every_tla_trace_without_divergence(self):
        traces = json.loads(TRACES_FILE.read_text())
        self.assertTrue(traces, "expected TLA+-generated traces")
        steps = 0
        for trace in traces:
            init = trace["states"][0]
            self.assertEqual(init["state"], "issued")
            ttl = init["expiry"] - init["now"]
            token = Token.issue(1, Role.USER, init["now"], ttl)
            terminal_seen = False

            self.assertEqual(token.state.value, init["state"])
            self.assertEqual(token.expires_at, init["expiry"])
            self.assertEqual(token.role.value, init["role"])
            self.assertEqual(terminal_seen, init["terminal_seen"])

            for step, action in enumerate(trace["actions"]):
                nxt = trace["states"][step + 1]
                if action == "Activate":
                    token.activate()
                elif action == "Refresh":
                    new_ttl = nxt["expiry"] - nxt["now"]
                    self.assertGreater(new_ttl, 0)
                    token.refresh(nxt["now"], new_ttl)
                elif action == "Revoke":
                    token.revoke()
                elif action == "Expire":
                    self.assertTrue(token.expire_if_due(nxt["now"]))
                elif action == "Tick":
                    pass
                else:
                    self.fail(f"unknown TLA+ action in trace: {action}")

                if token.state in (TokenState.REVOKED, TokenState.EXPIRED):
                    terminal_seen = True

                self.assertEqual(token.state.value, nxt["state"], f"action {action}")
                self.assertEqual(token.expires_at, nxt["expiry"], f"action {action}")
                self.assertEqual(token.role.value, nxt["role"], f"action {action}")
                self.assertEqual(terminal_seen, nxt["terminal_seen"], f"action {action}")
            steps += len(trace["actions"])
        print(f"python trace replay: {len(traces)} traces, {steps} steps, 0 divergences")
