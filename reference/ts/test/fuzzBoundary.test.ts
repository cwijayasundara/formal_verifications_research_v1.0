import test from "node:test";
import assert from "node:assert/strict";
import { runBoundaryFuzz, sampleInputs } from "../src/fuzz.ts";
import { fnv1a64Init, fnv1a64Update } from "../src/rng.ts";

// Also asserted by the Rust and Python fuzz tests.
const EXPECTED_DIGEST = 17890606705701469062n;

function fnv1a64(data: Uint8Array): bigint {
  return fnv1a64Update(fnv1a64Init(), data);
}

// Blank is rejected, because BigInt reads "" as 0.
function fuzzSeed(): bigint {
  const value = process.env.FUZZ_SEED ?? "1";
  if (value.trim() === "") throw new Error("FUZZ_SEED is blank");
  return BigInt(value);
}

test("bounded boundary fuzz is clean", () => {
  const iterations = Number(process.env.FUZZ_ITERATIONS ?? "2000");
  const seed = fuzzSeed();
  console.log(`FUZZ_SEED=${seed}`);
  const r = runBoundaryFuzz(seed, iterations);
  assert.equal(r.iterations, iterations);
  assert.deepEqual(r.failures, []);
});

test("inputs reach every branch of the normalizer", () => {
  const inputs = sampleInputs(1n, 2000);
  assert.ok(inputs.some((s) => s.includes("a")) && inputs.some((s) => s.includes("z")));
  assert.ok(inputs.some((s) => s !== s.trim()));
  assert.ok(inputs.some((s) => s.endsWith("\n")));
  assert.ok(inputs.some((s) => /[^\x00-\x7f]/.test(s)));
});

test("inputs are the same in every language", () => {
  const text = sampleInputs(1n, 2000).join("\0");
  assert.equal(fnv1a64(new TextEncoder().encode(text)), EXPECTED_DIGEST);
});

test("seed comes from the environment", () => {
  const saved = process.env.FUZZ_SEED;
  try {
    delete process.env.FUZZ_SEED;
    assert.equal(fuzzSeed(), 1n);
    const defaultInputs = sampleInputs(fuzzSeed(), 50);
    process.env.FUZZ_SEED = "9";
    assert.equal(fuzzSeed(), 9n);
    assert.notDeepEqual(sampleInputs(fuzzSeed(), 50), defaultInputs);
    for (const blank of ["", "  "]) {
      process.env.FUZZ_SEED = blank;
      assert.throws(() => fuzzSeed(), /FUZZ_SEED is blank/);
    }
  } finally {
    if (saved === undefined) delete process.env.FUZZ_SEED;
    else process.env.FUZZ_SEED = saved;
  }
});

test("boundary fuzzer is deterministic", () => {
  const a = runBoundaryFuzz(7n, 300);
  const b = runBoundaryFuzz(7n, 300);
  assert.equal(a.seed, b.seed);
  assert.equal(a.iterations, b.iterations);
  assert.deepEqual(a.failures, b.failures);
});
