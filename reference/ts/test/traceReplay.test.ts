import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { Token, type Role } from "../src/auth.ts";

interface ModelState {
  state: string;
  expiry: number;
  now: number;
  role: string;
  terminal_seen: boolean;
}

interface ModelTrace {
  actions: string[];
  states: ModelState[];
}

const tracesPath = path.resolve(import.meta.dirname, "../../verification/tla/traces.json");

function stateOf(token: Token): string {
  return token.state;
}

test("replays every TLA trace without divergence", () => {
  const traces = JSON.parse(fs.readFileSync(tracesPath, "utf8")) as ModelTrace[];
  assert.ok(traces.length > 0, "expected TLA+-generated traces");
  let steps = 0;
  for (const trace of traces) {
    const init = trace.states[0];
    assert.equal(init.state, "issued");
    const ttl = BigInt(init.expiry - init.now);
    const token = Token.issue(1, init.role as Role, BigInt(init.now), ttl);
    let terminalSeen = false;

    assert.equal(stateOf(token), init.state);
    assert.equal(token.expiresAt, BigInt(init.expiry));
    assert.equal(token.role, init.role);
    assert.equal(terminalSeen, init.terminal_seen);

    for (let step = 0; step < trace.actions.length; step += 1) {
      const action = trace.actions[step];
      const next = trace.states[step + 1];
      if (action === "Activate") {
        token.activate();
      } else if (action === "Refresh") {
        const newTtl = BigInt(next.expiry - next.now);
        assert.ok(newTtl > 0n);
        token.refresh(BigInt(next.now), newTtl);
      } else if (action === "Revoke") {
        token.revoke();
      } else if (action === "Expire") {
        assert.equal(token.expireIfDue(BigInt(next.now)), true);
      } else if (action === "Tick") {
        // no-op
      } else {
        assert.fail(`unknown TLA+ action in trace: ${action}`);
      }

      const currentState = stateOf(token);
      if (currentState === "revoked" || currentState === "expired") {
        terminalSeen = true;
      }

      assert.equal(currentState, next.state, `action ${action}`);
      assert.equal(token.expiresAt, BigInt(next.expiry), `action ${action}`);
      assert.equal(token.role, next.role, `action ${action}`);
      assert.equal(terminalSeen, next.terminal_seen, `action ${action}`);
    }
    steps += trace.actions.length;
  }
  console.log(`typescript trace replay: ${traces.length} traces, ${steps} steps, 0 divergences`);
});
