import test from "node:test";
import assert from "node:assert/strict";
import { runSeed, runSweep } from "../src/dst.ts";

// Blank is rejected, because BigInt reads "" as 0.
function dstStart(): bigint {
  const value = process.env.DST_START ?? "0";
  if (value.trim() === "") throw new Error("DST_START is blank");
  return BigInt(value);
}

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
  const start = dstStart();
  console.log(`DST_START=${start}`);
  const r = runSweep(start, seeds, steps);
  assert.equal(r.seeds, seeds);
  assert.deepEqual(r.violations, []);
  assert.ok(r.writeFailures > 0, "expected injected write failures");
  assert.ok(r.reloads > 0, "expected crash/reload steps");
});

test("start seed comes from the environment", () => {
  const saved = process.env.DST_START;
  try {
    delete process.env.DST_START;
    assert.equal(dstStart(), 0n);
    const defaultHash = runSeed(dstStart(), 100).traceHash;
    process.env.DST_START = "9";
    assert.equal(dstStart(), 9n);
    assert.notEqual(runSeed(dstStart(), 100).traceHash, defaultHash);
    for (const blank of ["", "  "]) {
      process.env.DST_START = blank;
      assert.throws(() => dstStart(), /DST_START is blank/);
    }
  } finally {
    if (saved === undefined) delete process.env.DST_START;
    else process.env.DST_START = saved;
  }
});

test("different seeds diverge", () => {
  const a = runSeed(1n, 100);
  const b = runSeed(2n, 100);
  assert.ok(a.traceHash !== b.traceHash || a.finalDigest !== b.finalDigest);
});
