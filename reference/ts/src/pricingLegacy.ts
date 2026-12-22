import {
  FREE_SHIPPING_THRESHOLD_CENTS,
  applyCoupon,
  shippingFee,
} from "./pricing.ts";

export function legacyOrderTotal(subtotalCents: number, percent: number): number {
  const discounted = applyCoupon(subtotalCents, percent);
  return discounted + shippingFee(subtotalCents);
}

export function isAllowlistedDifference(subtotalCents: number, percent: number): boolean {
  return (
    subtotalCents >= FREE_SHIPPING_THRESHOLD_CENTS &&
    applyCoupon(subtotalCents, percent) < FREE_SHIPPING_THRESHOLD_CENTS
  );
}
