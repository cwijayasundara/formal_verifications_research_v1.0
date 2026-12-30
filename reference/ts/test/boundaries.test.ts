// Every case generated from the approved plan's input limits (boundaries.json),
// checked against a formula written out here rather than taken from the library.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { applyCoupon, orderTotal, shippingFee } from "../src/pricing.ts";

type Case = Record<string, number>;
interface Requirement {
  id: string;
  symbol: string;
  accept: Case[];
  refuse: Case[];
}

const file = new URL("../../verification/plan/pricing/boundaries.json", import.meta.url);
const requirements: Requirement[] = JSON.parse(readFileSync(file, "utf8")).requirements;

const payable = (subtotal: bigint, percent: bigint): bigint => (subtotal * (100n - percent)) / 100n;
const fee = (total: bigint): bigint => (total >= 5000n ? 0n : 500n);
const total = (subtotal: bigint, percent: bigint): bigint =>
  payable(subtotal, percent) + fee(payable(subtotal, percent));

interface Known {
  names: string[];
  actual: (...args: number[]) => number;
  formula: (...args: bigint[]) => bigint;
}

const known: Record<string, Known> = {
  apply_coupon: { names: ["subtotal_cents", "percent"], actual: applyCoupon, formula: payable },
  shipping_fee: { names: ["total_after_discount_cents"], actual: shippingFee, formula: fee },
  order_total: { names: ["subtotal_cents", "percent"], actual: orderTotal, formula: total },
};

function cases(kind: "accept" | "refuse"): { entry: Known; args: number[]; label: string }[] {
  return requirements.flatMap((r) => {
    assert.ok(Object.hasOwn(known, r.symbol), `unknown symbol in boundaries.json: ${r.symbol}`);
    const entry = known[r.symbol];
    return r[kind].map((c) => {
      const label = `${r.symbol} ${JSON.stringify(c)}`;
      assert.deepEqual(Object.keys(c).sort(), [...entry.names].sort(), label);
      return { entry, args: entry.names.map((name) => c[name]), label };
    });
  });
}

test("accepted cases match the formula", () => {
  const accepted = cases("accept");
  assert.ok(accepted.length > 0, "boundaries.json holds no accepted cases");
  for (const r of requirements) {
    assert.ok(r.accept.length > 0, `${r.id} has no accepted cases`);
  }
  for (const { entry, args, label } of accepted) {
    assert.equal(BigInt(entry.actual(...args)), entry.formula(...args.map(BigInt)), label);
  }
});

test("refused cases throw RangeError", () => {
  const refused = cases("refuse");
  assert.ok(refused.length > 0, "boundaries.json holds no refused cases");
  for (const { entry, args, label } of refused) {
    assert.throws(() => entry.actual(...args), RangeError, label);
  }
});

test("values worked by hand", () => {
  assert.equal(applyCoupon(101, 10), 90);
  assert.equal(shippingFee(4999), 500);
  assert.equal(shippingFee(5000), 0);
  assert.equal(orderTotal(5000, 0), 5000);
  assert.equal(orderTotal(5000, 1), 5450);
  assert.equal(applyCoupon(99999999999, 1), 98999999999);
});
