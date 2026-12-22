import test from "node:test";
import assert from "node:assert/strict";
import { runBoundaryFuzz } from "../src/fuzz.ts";

test("bounded boundary fuzz is clean", () => {
  const iterations = Number(process.env.FUZZ_ITERATIONS ?? "2000");
  const r = runBoundaryFuzz(1n, iterations);
  assert.equal(r.iterations, iterations);
  assert.deepEqual(r.failures, []);
});

test("boundary fuzzer is deterministic", () => {
  const a = runBoundaryFuzz(7n, 300);
  const b = runBoundaryFuzz(7n, 300);
  assert.equal(a.seed, b.seed);
  assert.equal(a.iterations, b.iterations);
  assert.deepEqual(a.failures, b.failures);
});
