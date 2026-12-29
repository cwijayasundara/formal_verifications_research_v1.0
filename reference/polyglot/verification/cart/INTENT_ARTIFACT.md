# cart Intent Artifact

Generated from `PLAN.json` by `plan.py`. Do not edit by hand; edit the plan and run `plan.py render`.

## Intent

A cart adds up its prices in whole cents, applies one percentage coupon, then charges $5.00 shipping unless the discounted total reaches $50.00. An empty cart costs nothing. A cart that has items but comes to $0.00, for example with a 100% coupon, still pays shipping. The Python service and the TypeScript client must agree on every cent.

## Decision cards

### DC-CART-1 — When a coupon does not divide evenly, what is rounded down?

- **Status:** settled
- **Why it matters:** At 101 cents and 10 percent the two readings differ by one cent.
- **Option a: The discount** — The shop keeps the odd cent

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=101 | payable_cents=91 | accepts |

- **Option b: The discounted total** — The customer keeps the odd cent; this matches the existing pricing module

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=101 | payable_cents=90 | accepts |
  | percent=100, subtotal_cents=101 | payable_cents=0 | accepts |

- **Decision:** The discounted total, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Matches the approved pricing module (DC-PRICING-2), so both services charge the same cent. Chosen by Claude on the author's instruction.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-CART-2 — Does a discounted total of exactly $50.00 ship free?

- **Status:** settled
- **Why it matters:** Shoppers add items to reach the threshold exactly.
- **Option a: Yes, from $50.00** — Matches "orders of $50 or more"

  | Input | Output | Outcome |
  | --- | --- | --- |
  | total_cents=5000 | fee_cents=0 | accepts |
  | total_cents=4999 | fee_cents=500 | accepts |

- **Option b: No, only above $50.00** — Matches "orders over $50"

  | Input | Output | Outcome |
  | --- | --- | --- |
  | total_cents=5000 | fee_cents=500 | accepts |

- **Decision:** Yes, from $50.00, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Matches the inclusive $50.00 cutoff in the approved pricing module. Chosen by Claude on the author's instruction.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-CART-3 — What is the subtotal of an empty cart?

- **Status:** settled
- **Why it matters:** The checkout page shows totals before anything is added.
- **Option a: Zero** — Callers need no special case

  | Input | Output | Outcome |
  | --- | --- | --- |
  | prices=[] | subtotal_cents=0 | accepts |
  | prices=[1999, 501] | subtotal_cents=2500 | accepts |

- **Option b: Refuse it** — An empty checkout is an error

  | Input | Output | Outcome |
  | --- | --- | --- |
  | prices=[] | None | rejects |

- **Decision:** Zero, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** A sum over no items is zero, and the page can show a total before anything is added. Chosen by Claude on the author's instruction.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-CART-4 — What does an empty cart cost?

- **Status:** settled
- **Why it matters:** The page shows a total before anything is added, and 0 cents is below the free shipping threshold.
- **Option a: Nothing** — There is nothing to ship

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=0, prices=[] | due_cents=0 | accepts |
  | percent=10, prices=[5555] | due_cents=5499 | accepts |

- **Option b: The shipping fee** — One rule with no exception, but an empty page shows $5.00

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=0, prices=[] | due_cents=500 | accepts |

- **Decision:** Nothing, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** There is nothing to ship, so an empty page should not show $5.00. Chosen by Claude on the author's instruction.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

## Spec landscape

| Requirement | Disposition | Critical | Entrypoint | Decisions | Evidence |
| --- | --- | --- | --- | --- | --- |
| R1 | **Prove** | yes | subtotal | DC-CART-3 |  |
| R2 | **Prove** | yes | apply_coupon | DC-CART-1 |  |
| R3 | **Prove** | yes | shipping_fee | DC-CART-2 |  |
| R4 | **Prove** | yes | subtotal | DC-CART-3 |  |
| R5 | **Prove** | yes | applyCoupon | DC-CART-1 |  |
| R6 | **Prove** | yes | shippingFee | DC-CART-2 |  |
| R7 | **Test** | no | checkout | — | tests/cart.test.ts and tests/test_cart.py, from one shared case list |
| R8 | **Prove** | yes | amount_due | DC-CART-1, DC-CART-2, DC-CART-3, DC-CART-4 |  |
| R9 | **Prove** | yes | amountDue | DC-CART-1, DC-CART-2, DC-CART-3, DC-CART-4 |  |
| R10 | **Test** | no | checkout | — | tests/test_cart.py::test_both_languages_give_the_same_answer |

## Assumed, not yet approved

None.

## Out of scope

- tax and currency conversion
- more than one coupon per order

## Trusted inputs

- js-number: whole numbers within the contract limits, enforced by parsePrices and parsePercent and tested (not signed off)
- python-types: a list of whole numbers and a whole percent, enforced by parse_prices and parse_percent and tested (not signed off)

## Approval

- ready by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `f348e12542f3`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `f348e12542f3`
- ready by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `537272e4e5a5`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `537272e4e5a5`
- ready by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `c190beccc932`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `c190beccc932`

Current state: **approved**
