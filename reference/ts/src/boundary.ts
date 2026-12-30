import { MAX_SUBTOTAL_CENTS } from "./pricing.ts";

const U64_MAX = (1n << 64n) - 1n;
const U64_RE = /^\+?[0-9]+$/;

export interface PriceRule {
  thresholdCents: bigint;
  feeCents: bigint;
}

export function parseU64(raw: string): bigint | null {
  if (!U64_RE.test(raw)) {
    return null;
  }
  const value = BigInt(raw);
  if (value > U64_MAX) {
    return null;
  }
  return value;
}

export function encodeRule(rule: PriceRule): string {
  return `${rule.thresholdCents}:${rule.feeCents}`;
}

// TRUSTED: persisted rule text is parsed outside the verified arithmetic core; malformed input must be rejected
// TRUSTED-TEST: ts/test/boundary.test.ts::decode_rule_parses_valid_and_rejects_malformed
export function decodeRule(raw: string): PriceRule | null {
  const parts = raw.split(":");
  if (parts.length !== 2) {
    return null;
  }
  const threshold = parseU64(parts[0]);
  const fee = parseU64(parts[1]);
  if (threshold === null || fee === null) {
    return null;
  }
  return { thresholdCents: threshold, feeCents: fee };
}

export function normalizeCouponCode(raw: string): string {
  return raw.trim().replace(/[a-z]/g, (c) => c.toUpperCase());
}

// TRUSTED: coupon percent arrives as untrusted text; the boundary trims, strips an optional percent sign, and rejects values above 100
// TRUSTED-TEST: ts/test/boundary.test.ts::parse_coupon_percent_accepts_values_in_range
export function parseCouponPercent(raw: string): bigint | null {
  const trimmed = raw.trim();
  const withoutSuffix = trimmed.endsWith("%") ? trimmed.slice(0, -1) : trimmed;
  const digits = withoutSuffix.trim();
  if (digits === "") {
    return null;
  }
  const value = parseU64(digits);
  if (value === null || value > 100n) {
    return null;
  }
  return value;
}

// TRUSTED: subtotal arrives as untrusted text; the boundary refuses values above the supported maximum before the verified core runs
// TRUSTED-TEST: ts/test/boundary.test.ts::parse_subtotal_cents_accepts_only_the_supported_range
export function parseSubtotalCents(raw: string): bigint | null {
  // Trims exactly space, tab, CR and LF: the built-in trims differ between Rust, Python and JavaScript.
  // A loop, because an end-anchored regex takes quadratic time on a long inner run of spaces.
  const trimmable = " \t\r\n";
  let start = 0;
  let end = raw.length;
  while (start < end && trimmable.includes(raw[start])) start += 1;
  while (end > start && trimmable.includes(raw[end - 1])) end -= 1;
  const value = parseU64(raw.slice(start, end));
  if (value === null || value > BigInt(MAX_SUBTOTAL_CENTS)) {
    return null;
  }
  return value;
}
