import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { checkout, parsePercent, parsePrices } from "../src/boundary.ts";
import { amountDue, applyCoupon, shippingFee, subtotal } from "../src/cart.ts";

const cases = JSON.parse(readFileSync(new URL("./cases.json", import.meta.url), "utf8"));

test("subtotal adds every price", () => {
  assert.equal(subtotal([]), 0);
  assert.equal(subtotal([1999, 501]), 2500);
});

test("coupon stays exact at the largest cart the boundary allows", () => {
  const largest = 1_000 * 100_000_000;
  assert.ok(Number.isSafeInteger(largest * 100));
  for (let percent = 0; percent <= 100; percent++) {
    const exact = (BigInt(largest - 1) * BigInt(100 - percent)) / 100n;
    assert.equal(BigInt(applyCoupon(largest - 1, percent)), exact);
  }
});

test("shipping changes at 5000", () => {
  assert.deepEqual([4999, 5000, 5001].map(shippingFee), [500, 0, 0]);
});

test("amount due uses the discounted total for shipping", () => {
  assert.equal(amountDue([5555], 10), 5499);
  assert.equal(amountDue([5500], 10), 5450);
  assert.equal(amountDue([5556], 10), 5000);
  assert.equal(amountDue([], 10), 0);
});

test("boundary accepts only whole prices in range", () => {
  for (const raw of cases.prices.accept) assert.deepEqual(parsePrices(raw), JSON.parse(raw), raw);
  for (const raw of cases.prices.refuse) assert.equal(parsePrices(raw), null, raw);
  assert.equal(parsePrices(JSON.stringify(Array(1_000).fill(1)))?.length, 1_000);
  assert.equal(parsePrices(JSON.stringify(Array(1_001).fill(1))), null);
});

test("boundary accepts only whole percents from 0 to 100", () => {
  for (const raw of cases.percent.accept) assert.equal(parsePercent(raw), JSON.parse(raw), raw);
  for (const raw of cases.percent.refuse) assert.equal(parsePercent(raw), null, raw);
});

test("checkout refuses a request when either part is bad", () => {
  assert.equal(checkout("[5555]", "10"), 5499);
  assert.equal(checkout("[5555]", "101"), null);
  assert.equal(checkout("[-1]", "10"), null);
});
