import test from "node:test";
import assert from "node:assert/strict";
import { runSeed, runSweep } from "../src/dst.ts";

test("same seed replays identically", () => {
  const a = runSeed(42n, 200);
  const b = runSeed(42n, 200);
  assert.equal(a.seed, 42n);
  assert.equal(a.steps, 200);
  assert.equal(a.traceHash, b.traceHash);
  assert.equal(a.finalDigest, b.finalDigest);
  assert.equal(a.writeFailures, b.writeFailures);
  assert.equal(a.reloads, b.reloads);
  assert.deepEqual(a.violations, []);
});

test("sweep uses env budget and exercises faults", () => {
  const seeds = Number(process.env.DST_SWEEP ?? "200");
  const steps = Number(process.env.DST_STEPS ?? "100");
  const r = runSweep(0n, seeds, steps);
  assert.equal(r.seeds, seeds);
  assert.deepEqual(r.violations, []);
  assert.ok(r.writeFailures > 0, "expected injected write failures");
  assert.ok(r.reloads > 0, "expected crash/reload steps");
});

test("different seeds diverge", () => {
  const a = runSeed(1n, 100);
  const b = runSeed(2n, 100);
  assert.ok(a.traceHash !== b.traceHash || a.finalDigest !== b.finalDigest);
});
