// Seeded defect: free-shipping cutoff is exclusive instead of inclusive.
//@ requires: total >= 0n
//@ ensures: result == (total >= 5000n ? 0n : 500n)
export function shippingFeeExclusive(total: bigint): bigint {
  return total > 5000n ? 0n : 500n;
}

// Seeded defect: coupon factor is 101 - percent instead of 100 - percent.
//@ requires: subtotal >= 0n && percent >= 0n && percent <= 100n
//@ ensures: result == floorDiv(subtotal * (100n - percent), 100n)
export function applyCouponFactor(subtotal: bigint, percent: bigint): bigint {
  return floorDiv(subtotal * (101n - percent), 100n);
}

// Seeded defect: rounds half up instead of floor.
//@ requires: subtotal >= 0n && percent >= 0n && percent <= 100n
//@ ensures: result == floorDiv(subtotal * (100n - percent), 100n)
export function applyCouponRoundUp(subtotal: bigint, percent: bigint): bigint {
  return floorDiv(subtotal * (100n - percent) + 99n, 100n);
}
