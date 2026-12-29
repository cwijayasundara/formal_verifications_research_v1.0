# Verification — cart

**Overall verdict: PARTLY PROVEN**

Computed by `proof_pack.py` from current evidence files; model claims are not counted.

## Module `cart` — PARTLY PROVEN

- Formal evidence: proof.python, proof.typescript
- Spec mutation: 38/38 killed
- Trust gate: 0 escapes, 4 trusted boundaries
- Plan: approved, approved by Chaminda Wijayasundara on 2026-12-29, reviewed by claude

### Reasons

- plan: trusted input js-number is not signed off
- plan: trusted input python-types is not signed off
- plan: independently reviewed by 1 model family(ies); two different families must approve the current plan content

### Requirements

| ID | Statement | Critical | Status | Evidence |
| --- | --- | --- | --- | --- |
| R1 | Python: the subtotal is the exact sum of the prices, for any number of items. | yes | proven | nagini: proved |
| R2 | Python: a coupon leaves the discounted total rounded down to a whole cent. | yes | proven | nagini: proved |
| R3 | Python: shipping is free from 5000 cents and costs 500 cents below that. | yes | proven | nagini: proved |
| R4 | TypeScript: the subtotal is the exact sum of the prices, for any cart of at most 1000 prices of at most 100000000 cents. | yes | proven | lemmascript: proved |
| R5 | TypeScript: a coupon leaves the discounted total rounded down to a whole cent, for subtotals up to 100000000000 cents. | yes | proven | lemmascript: proved |
| R6 | TypeScript: shipping is free from 5000 cents and costs 500 cents below that. | yes | proven | lemmascript: proved |
| R7 | Both languages accept only 0 to 1000 whole prices from 0 to 100000000 cents and a whole coupon percent from 0 to 100, and refuse the whole request otherwise. Numbers are judged after JSON parsing, which rounds digits beyond double precision. | no | tested | tests/cart.test.ts and tests/test_cart.py, from one shared case list |
| R8 | Python: the amount to pay is the discounted total plus shipping decided on the discounted total, and zero for an empty cart. | yes | proven | nagini: proved |
| R9 | TypeScript: the amount to pay is the discounted total plus shipping decided on the discounted total, and zero for an empty cart, for any cart of at most 1000 prices of at most 100000000 cents. | yes | proven | lemmascript: proved |
| R10 | Both languages give the same answer, or both refuse, for the same request text. | no | tested | tests/test_cart.py::test_both_languages_give_the_same_answer |

## Plan

- State: approved
- Requirements traced: 10/10
- Independent review: claude

## Next step

`/formal-verification:formalize-verify cart`
