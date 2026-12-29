// Untyped request text becomes cart input here; everything past this point is proved.
import { amountDue } from "./cart.ts";

const MAX_PRICE_CENTS = 100_000_000;
const MAX_ITEMS = 1_000;

function parseJson(raw: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    return undefined;
  }
}

function isWhole(value: unknown, max: number): value is number {
  return Number.isSafeInteger(value) && (value as number) >= 0 && (value as number) <= max;
}

// TRUSTED: JSON parsing and number checks run outside the proof, which assumes whole numbers within the limits
// TRUSTED-TEST: tests/cart.test.ts::boundary accepts only whole prices in range
export function parsePrices(raw: string): number[] | null {
  const value = parseJson(raw);
  if (!Array.isArray(value) || value.length > MAX_ITEMS) return null;
  return value.every((p) => isWhole(p, MAX_PRICE_CENTS)) ? (value as number[]) : null;
}

// TRUSTED: the coupon percent is checked here, outside the proof, which assumes a whole number from 0 to 100
// TRUSTED-TEST: tests/cart.test.ts::boundary accepts only whole percents from 0 to 100
export function parsePercent(raw: string): number | null {
  const value = parseJson(raw);
  return isWhole(value, 100) ? value : null;
}

/** The amount to pay for request text, or null when any part of it is refused. */
export function checkout(rawPrices: string, rawPercent: string): number | null {
  const prices = parsePrices(rawPrices);
  const percent = parsePercent(rawPercent);
  return prices === null || percent === null ? null : amountDue(prices, percent);
}
