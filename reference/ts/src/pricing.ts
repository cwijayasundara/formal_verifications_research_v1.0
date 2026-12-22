export const FREE_SHIPPING_THRESHOLD_CENTS = 5_000;
export const SHIPPING_FEE_CENTS = 500;
export const MAX_SUBTOTAL_CENTS = 100_000_000_000;

function validate(subtotalCents: number, percent: number): void {
  if (!Number.isInteger(subtotalCents) || subtotalCents < 0 || subtotalCents > MAX_SUBTOTAL_CENTS) {
    throw new RangeError("subtotal exceeds supported range");
  }
  if (!Number.isInteger(percent) || percent < 0 || percent > 100) {
    throw new RangeError("coupon percent must be in 0..=100");
  }
}

export function applyCoupon(subtotalCents: number, percent: number): number {
  validate(subtotalCents, percent);
  return Math.floor((subtotalCents * (100 - percent)) / 100);
}

export function shippingFee(totalAfterDiscountCents: number): number {
  if (!Number.isInteger(totalAfterDiscountCents) || totalAfterDiscountCents < 0) {
    throw new RangeError("total must be a non-negative integer");
  }
  return totalAfterDiscountCents >= FREE_SHIPPING_THRESHOLD_CENTS ? 0 : SHIPPING_FEE_CENTS;
}

export function orderTotal(subtotalCents: number, percent: number): number {
  validate(subtotalCents, percent);
  const discounted = applyCoupon(subtotalCents, percent);
  return discounted + shippingFee(discounted);
}
