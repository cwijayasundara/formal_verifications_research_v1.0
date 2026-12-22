//@ requires: subtotal >= 0n && percent >= 0n && percent <= 100n
//@ ensures: result == floorDiv(subtotal * (100n - percent), 100n)
export function applyCoupon(subtotal: bigint, percent: bigint): bigint {
  return floorDiv(subtotal * (100n - percent), 100n);
}

//@ requires: total >= 0n
//@ ensures: result == (total >= 5000n ? 0n : 500n)
export function shippingFee(total: bigint): bigint {
  return total >= 5000n ? 0n : 500n;
}

//@ requires: subtotal >= 0n && percent >= 0n && percent <= 100n
//@ ensures: result == applyCoupon(subtotal, percent) + shippingFee(applyCoupon(subtotal, percent))
export function orderTotal(subtotal: bigint, percent: bigint): bigint {
  const discounted = applyCoupon(subtotal, percent);
  const fee = shippingFee(discounted);
  return discounted + fee;
}
