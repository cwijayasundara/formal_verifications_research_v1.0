# Pricing Intent Artifact

## Plain-Language Intent

Customers receive a percentage coupon on a subtotal in cents. The discounted total is rounded down to whole cents (decision `DC-PRICING-2` in `../plan/pricing/PLAN.json`: at subtotal 101 and 10% the customer pays 90). Shipping costs `$5.00` unless the **discounted** total is at least `$50.00`, in which case shipping is free. The order total is the discounted subtotal plus the shipping fee. Inputs outside the supported domain (`subtotal > MAX_SUBTOTAL_CENTS` or `percent > 100`) are rejected at the trusted boundary.

## Decision Cards

- **DC-PRICING-1 — Shipping cutoff boundary.** Is `$50.00` exactly free shipping, or must the discounted total exceed `$50.00`? **Decision:** inclusive at `>= 5000` cents, evaluated after the coupon.
- **DC-PRICING-2 — Rounding and coupon extremes.** Round half-up or floor? What do `0%` and `100%` mean? **Decision:** floor rounding; `0%` leaves the subtotal unchanged; `100%` produces zero cents.
- **DC-PRICING-3 — Ordering and migration oracle.** Does the legacy implementation that checks the cutoff before the coupon count as a bug or an intended change? **Decision:** intended migration change; it is the only allowlisted difference between `pricing_legacy::legacy_order_total` and the new order total.
- **DC-PRICING-4 — Input domain.** What happens above the supported maximum subtotal or above `100%`? **Decision:** `MAX_SUBTOTAL_CENTS = 100_000_000_000`; the trusted boundary rejects larger input. The verified core assumes valid inputs.

## Spec Landscape

| Requirement | Disposition | Evidence |
| --- | --- | --- |
| `apply_coupon` floor formula and `<= subtotal` | **Prove** | Verus `ensures` + property tests |
| `shipping_fee` biconditional (`fee == 0` iff `total >= 5000`) | **Prove** | Verus `ensures` + SPOTs |
| `order_total` coupon-then-shipping composition | **Prove** | Verus `ensures` + SPOTs |
| External text parsing (`decode_rule`, `parse_coupon_percent`) | **Trust + empirical test** | `// TRUSTED:` wrappers in `src/boundary.rs`, `tests/trusted_boundary.rs` |
| Legacy behavioral parity except cutoff ordering | **Test** | `tests/differential.rs` with allowlist predicate |
| Runtime latency, memory, side channels | **Not applicable** | Outside this functional spec |
