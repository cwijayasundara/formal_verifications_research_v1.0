import test from "node:test";
import assert from "node:assert/strict";
import * as fc from "fast-check";
import {
  FREE_SHIPPING_THRESHOLD_CENTS,
  MAX_SUBTOTAL_CENTS,
  SHIPPING_FEE_CENTS,
  applyCoupon,
  orderTotal,
  shippingFee,
} from "../src/pricing.ts";
import { isAllowlistedDifference, legacyOrderTotal } from "../src/pricingLegacy.ts";

const subtotal = fc.integer({ min: 0, max: MAX_SUBTOTAL_CENTS });
const percent = fc.integer({ min: 0, max: 100 });
// Blank is rejected first, because BigInt and Number both read "" as 0. BigInt
// then throws on anything that is not a whole number.
function propSeed(): number {
  const value = process.env.PROP_SEED ?? "42";
  if (value.trim() === "") throw new Error("PROP_SEED is blank");
  return Number(BigInt(value));
}

const fcConfig = { seed: propSeed(), numRuns: 200 };
console.log(`PROP_SEED=${fcConfig.seed}`);

test("seed comes from the environment", async () => {
  const saved = process.env.PROP_SEED;
  const draw = () => fc.sample(subtotal, { seed: propSeed(), numRuns: 50 });
  try {
    delete process.env.PROP_SEED;
    assert.equal(propSeed(), 42);
    const defaultDraw = await draw();
    assert.deepEqual(await draw(), defaultDraw);
    process.env.PROP_SEED = "9";
    assert.equal(propSeed(), 9);
    assert.notDeepEqual(await draw(), defaultDraw);
    for (const blank of ["", "  "]) {
      process.env.PROP_SEED = blank;
      assert.throws(() => propSeed(), /PROP_SEED is blank/);
    }
  } finally {
    if (saved === undefined) delete process.env.PROP_SEED;
    else process.env.PROP_SEED = saved;
  }
});

test("order total matches contract", async () => {
  await fc.assert(
    fc.property(subtotal, percent, (s, p) => {
      const discounted = Math.floor((s * (100 - p)) / 100);
      const expected = discounted + (discounted >= FREE_SHIPPING_THRESHOLD_CENTS ? 0 : SHIPPING_FEE_CENTS);
      assert.equal(orderTotal(s, p), expected);
    }),
    fcConfig,
  );
});

test("shipping cutoff is inclusive", async () => {
  await fc.assert(
    fc.property(fc.integer({ min: 0, max: 10_000 }), (extra) => {
      assert.equal(shippingFee(FREE_SHIPPING_THRESHOLD_CENTS + extra), 0);
      if (extra > 0) assert.equal(shippingFee(FREE_SHIPPING_THRESHOLD_CENTS - 1), SHIPPING_FEE_CENTS);
      assert.equal(shippingFee(FREE_SHIPPING_THRESHOLD_CENTS), 0);
    }),
    fcConfig,
  );
});

test("coupon extremes and bounds", async () => {
  await fc.assert(
    fc.property(subtotal, percent, (s, p) => {
      assert.equal(applyCoupon(s, 0), s);
      assert.equal(applyCoupon(s, 100), 0);
      const discounted = applyCoupon(s, p);
      assert.ok(discounted >= 0 && discounted <= s);
      assert.equal(discounted, Math.floor((s * (100 - p)) / 100));
    }),
    fcConfig,
  );
});

test("differential legacy only differs when allowlisted", async () => {
  await fc.assert(
    fc.property(subtotal, percent, (s, p) => {
      assert.equal(legacyOrderTotal(s, p) !== orderTotal(s, p), isAllowlistedDifference(s, p));
    }),
    fcConfig,
  );
});

test("empty order, and totals that are not whole or not positive", () => {
  assert.equal(applyCoupon(0, 10), 0);
  assert.equal(orderTotal(0, 10), SHIPPING_FEE_CENTS);
  for (const total of [-1, 0.5, 5_000.5, Number.NaN]) {
    assert.throws(() => shippingFee(total), RangeError);
  }
});

test("invalid inputs throw RangeError", () => {
  for (const [s, p] of [
    [-1, 10],
    [MAX_SUBTOTAL_CENTS + 1, 10],
    [100, -1],
    [100, 101],
  ] as Array<[number, number]>) {
    assert.throws(() => orderTotal(s, p), RangeError);
    assert.throws(() => applyCoupon(s, p), RangeError);
  }
});
