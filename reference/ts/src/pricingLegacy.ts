// Legacy pricing oracle used for differential testing (mirrors Rust pricing_legacy.rs).
// It has its own constants and arithmetic on purpose: an oracle that calls the code it
// checks cannot see its defects.

const FREE_SHIPPING_THRESHOLD_CENTS = 5_000;
const SHIPPING_FEE_CENTS = 500;
const MAX_SUBTOTAL_CENTS = 100_000_000_000;

function discountedTotal(subtotalCents: number, percent: number): number {
  if (!Number.isInteger(subtotalCents) || subtotalCents < 0 || subtotalCents > MAX_SUBTOTAL_CENTS) {
    throw new RangeError("subtotal exceeds supported range");
  }
  if (!Number.isInteger(percent) || percent < 0 || percent > 100) {
    throw new RangeError("coupon percent must be in 0..=100");
  }
  return Math.floor((subtotalCents * (100 - percent)) / 100);
}

export function legacyOrderTotal(subtotalCents: number, percent: number): number {
  const discounted = discountedTotal(subtotalCents, percent);
  const fee = subtotalCents >= FREE_SHIPPING_THRESHOLD_CENTS ? 0 : SHIPPING_FEE_CENTS;
  return discounted + fee;
}

export function isAllowlistedDifference(subtotalCents: number, percent: number): boolean {
  return (
    subtotalCents >= FREE_SHIPPING_THRESHOLD_CENTS &&
    discountedTotal(subtotalCents, percent) < FREE_SHIPPING_THRESHOLD_CENTS
  );
}
