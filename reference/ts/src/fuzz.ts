import {
  decodeRule,
  encodeRule,
  normalizeCouponCode,
  parseCouponPercent,
  parseSubtotalCents,
  parseU64,
  type PriceRule,
} from "./boundary.ts";
import { MAX_SUBTOTAL_CENTS } from "./pricing.ts";
import { SplitMix64 } from "./rng.ts";

const ALPHABET = "0123456789:%".split("");
// Letters, whitespace and non-ASCII, so the normalizer's trim and upper-casing are exercised.
const TEXT_ALPHABET = "azmAZM09-_% \t\néß".split("");

export interface FuzzFailure {
  iteration: number;
  input: string;
  invariant: string;
}

export interface FuzzReport {
  seed: bigint;
  iterations: number;
  failures: FuzzFailure[];
}

function sameRule(a: PriceRule | null, b: PriceRule | null): boolean {
  if (a === b) return true;
  if (a === null || b === null) return false;
  return a.thresholdCents === b.thresholdCents && a.feeCents === b.feeCents;
}

function checkDecodeRule(raw: string): string | null {
  const parts = raw.split(":");
  let expected: PriceRule | null = null;
  if (parts.length === 2) {
    const a = parseU64(parts[0]);
    const b = parseU64(parts[1]);
    if (a !== null && b !== null) {
      expected = { thresholdCents: a, feeCents: b };
    }
  }
  const actual = decodeRule(raw);
  if (!sameRule(actual, expected)) {
    return `decode_rule(${JSON.stringify(raw)}) = ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`;
  }
  if (actual !== null && !sameRule(decodeRule(encodeRule(actual)), actual)) {
    return `encode/decode round-trip failed for ${JSON.stringify(actual)}`;
  }
  return null;
}

function checkParseCouponPercent(raw: string): string | null {
  const actual = parseCouponPercent(raw);
  if (actual !== null && actual > 100n) {
    return `parse_coupon_percent(${JSON.stringify(raw)}) = ${actual} > 100`;
  }
  const trimmed = raw.trim();
  const withoutSuffix = trimmed.endsWith("%") ? trimmed.slice(0, -1) : trimmed;
  const digits = withoutSuffix.trim();
  let expected: bigint | null = null;
  if (digits !== "") {
    const value = parseU64(digits);
    if (value !== null && value <= 100n) {
      expected = value;
    }
  }
  if (actual !== expected) {
    return `parse_coupon_percent(${JSON.stringify(raw)}) = ${String(actual)}, expected ${String(expected)}`;
  }
  return null;
}

function checkNormalize(raw: string): string | null {
  const actual = normalizeCouponCode(raw);
  const expected = raw
    .trim()
    .replace(/[a-z]/g, (c) => c.toUpperCase());
  if (actual !== expected) {
    return `normalize_coupon_code(${JSON.stringify(raw)}) = ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`;
  }
  if (normalizeCouponCode(actual) !== actual) {
    return `normalize_coupon_code not idempotent for ${JSON.stringify(raw)}`;
  }
  return null;
}

function checkParseSubtotalCents(raw: string): string | null {
  // Worked out without parseU64, so it shares no parser with the code under test.
  const text = /^[ \t\r\n]*([^]*?)[ \t\r\n]*$/.exec(raw)![1];
  const digits = text.startsWith("+") ? text.slice(1) : text;
  const significant = digits.replace(/^0+/, "");
  let expected: bigint | null = null;
  if (/^[0-9]+$/.test(digits) && significant.length <= 12) {
    const value = BigInt(`0${significant}`);
    if (value <= BigInt(MAX_SUBTOTAL_CENTS)) {
      expected = value;
    }
  }
  const actual = parseSubtotalCents(raw);
  if (actual !== expected) {
    return `parse_subtotal_cents(${JSON.stringify(raw)}) = ${String(actual)}, expected ${String(expected)}`;
  }
  return null;
}

function checkAll(raw: string): string | null {
  return (
    checkDecodeRule(raw) ??
    checkParseCouponPercent(raw) ??
    checkParseSubtotalCents(raw) ??
    checkNormalize(raw)
  );
}

function shrink(input: string): string {
  let current = [...input];
  for (;;) {
    let changed = false;
    for (let i = 0; i < current.length; i += 1) {
      const candidate = [...current.slice(0, i), ...current.slice(i + 1)];
      if (checkAll(candidate.join("")) !== null) {
        current = candidate;
        changed = true;
        break;
      }
    }
    if (!changed) break;
  }
  return current.join("");
}

function generate(rng: SplitMix64): string {
  const mode = rng.below(12);
  if (mode < 6) {
    const length = rng.below(25);
    let out = "";
    for (let i = 0; i < length; i += 1) {
      out += ALPHABET[rng.below(ALPHABET.length)];
    }
    return out;
  }
  if (mode < 8) {
    return `${rng.nextU64() % 100000n}:${rng.nextU64() % 100000n}`;
  }
  if (mode === 8) {
    const suffix = rng.below(2) === 0 ? "%" : "";
    return `${rng.below(120)}${suffix}`;
  }
  if (mode === 9) {
    return `${rng.nextU64()}:${rng.below(5000)}:${rng.below(500)}`;
  }
  const length = rng.below(25);
  let out = "";
  for (let i = 0; i < length; i += 1) {
    out += TEXT_ALPHABET[rng.below(TEXT_ALPHABET.length)];
  }
  return out;
}

/** The first `count` inputs the fuzzer generates for `seed`. */
export function sampleInputs(seed: bigint, count: number): string[] {
  const rng = new SplitMix64(seed);
  return Array.from({ length: count }, () => generate(rng));
}

export function runBoundaryFuzz(seed: bigint, iterations: number): FuzzReport {
  const rng = new SplitMix64(seed);
  const failures: FuzzFailure[] = [];
  for (let iteration = 0; iteration < iterations; iteration += 1) {
    const input = generate(rng);
    const invariant = checkAll(input);
    if (invariant !== null) {
      failures.push({ iteration, input: shrink(input), invariant });
    }
  }
  return { seed, iterations, failures };
}
