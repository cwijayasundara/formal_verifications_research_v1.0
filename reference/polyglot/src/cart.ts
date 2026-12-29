// Cart totals in whole cents. The limits keep every step inside the range where JavaScript numbers are exact. LemmaScript reads the //@ lines; they are comments at run time.
const FREE_SHIPPING_CENTS = 5000;
const SHIPPING_CENTS = 500;

// Specification only: the sum of the first n prices.
//@ requires 0 <= n && n <= prices.length
//@ decreases n
export function sumTo(prices: number[], n: number): number {
  if (n <= 0) return 0;
  return sumTo(prices, n - 1) + prices[n - 1];
}

//@ requires prices.length <= 1000
//@ requires forall(k, 0 <= k && k < prices.length ==> prices[k] >= 0 && prices[k] <= 100000000)
//@ ensures \result === sumTo(prices, prices.length)
//@ ensures \result >= 0 && \result <= 100000000000
export function subtotal(prices: number[]): number {
  let total = 0;
  let i = 0;
  while (i < prices.length) {
    //@ invariant 0 <= i && i <= prices.length
    //@ invariant total === sumTo(prices, i)
    //@ invariant total >= 0 && total <= i * 100000000
    //@ decreases prices.length - i
    total = total + prices[i];
    i = i + 1;
  }
  return total;
}

//@ requires subtotalCents >= 0 && subtotalCents <= 100000000000
//@ requires percent >= 0 && percent <= 100
//@ ensures \result * 100 <= subtotalCents * (100 - percent)
//@ ensures subtotalCents * (100 - percent) < \result * 100 + 100
//@ ensures \result >= 0 && \result <= subtotalCents
export function applyCoupon(subtotalCents: number, percent: number): number {
  return Math.floor((subtotalCents * (100 - percent)) / 100);
}

//@ requires totalCents >= 0
//@ ensures totalCents >= 5000 ==> \result === 0
//@ ensures totalCents < 5000 ==> \result === 500
export function shippingFee(totalCents: number): number {
  return totalCents >= FREE_SHIPPING_CENTS ? 0 : SHIPPING_CENTS;
}

//@ requires prices.length <= 1000
//@ requires forall(k, 0 <= k && k < prices.length ==> prices[k] >= 0 && prices[k] <= 100000000)
//@ requires percent >= 0 && percent <= 100
//@ ensures prices.length === 0 ==> \result === 0
//@ ensures prices.length > 0 && Math.floor((sumTo(prices, prices.length) * (100 - percent)) / 100) >= 5000 ==> \result === Math.floor((sumTo(prices, prices.length) * (100 - percent)) / 100)
//@ ensures prices.length > 0 && Math.floor((sumTo(prices, prices.length) * (100 - percent)) / 100) < 5000 ==> \result === Math.floor((sumTo(prices, prices.length) * (100 - percent)) / 100) + 500
export function amountDue(prices: number[], percent: number): number {
  if (prices.length === 0) return 0;
  const discounted = applyCoupon(subtotal(prices), percent);
  return discounted + shippingFee(discounted);
}
