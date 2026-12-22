import test from "node:test";
import assert from "node:assert/strict";
import {
  decodeRule,
  encodeRule,
  normalizeCouponCode,
  parseCouponPercent,
  type PriceRule,
} from "../src/boundary.ts";

function decode_rule_parses_valid_and_rejects_malformed(): void {
  assert.deepEqual(decodeRule("5000:500"), { thresholdCents: 5000n, feeCents: 500n });
  assert.deepEqual(decodeRule("18446744073709551615:0"), {
    thresholdCents: 18446744073709551615n,
    feeCents: 0n,
  });
  for (const bad of [
    "",
    "1",
    "1:2:3",
    ":2",
    "1:",
    "a:2",
    "1_0:2",
    "-1:2",
    " 1:2",
    "1:2 ",
    "18446744073709551616:0",
  ]) {
    assert.equal(decodeRule(bad), null, `input ${JSON.stringify(bad)}`);
  }
}
test("decode_rule parses valid and rejects malformed", decode_rule_parses_valid_and_rejects_malformed);

function parse_coupon_percent_accepts_values_in_range(): void {
  assert.equal(parseCouponPercent("0"), 0n);
  assert.equal(parseCouponPercent("100%"), 100n);
  assert.equal(parseCouponPercent(" 25 % "), 25n);
  for (const bad of ["", "101", "abc", "-1", "1.5", "%", "1%%", "1_0"]) {
    assert.equal(parseCouponPercent(bad), null, `input ${JSON.stringify(bad)}`);
  }
}
test("parse_coupon_percent accepts values in range", parse_coupon_percent_accepts_values_in_range);

test("encode/decode round trip", () => {
  const rules: PriceRule[] = [
    { thresholdCents: 0n, feeCents: 0n },
    { thresholdCents: 5000n, feeCents: 500n },
    { thresholdCents: 0n, feeCents: 18446744073709551615n },
  ];
  for (const rule of rules) {
    assert.deepEqual(decodeRule(encodeRule(rule)), rule);
  }
});

test("normalize coupon code is idempotent", () => {
  assert.equal(normalizeCouponCode("  saVe10% "), "SAVE10%");
  assert.equal(normalizeCouponCode("é"), "é");
  assert.equal(normalizeCouponCode(normalizeCouponCode(" saVe10% ")), "SAVE10%");
});
