# PR Verification Receipt — cart

## Verification Receipt

**Commit:** `working-tree`
**Verified-By:** `verification-evidence, formal-gate, proof_pack`
**Verdict:** `PARTLY PROVEN`

| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |
| --- | --- | --- | --- |
| Python: the subtotal is the exact sum of the prices, for any number of items. (`R1`) | **Proven** | nagini: proved | critical requirement; module `cart` |
| Python: a coupon leaves the discounted total rounded down to a whole cent. (`R2`) | **Proven** | nagini: proved | critical requirement; module `cart` |
| Python: shipping is free from 5000 cents and costs 500 cents below that. (`R3`) | **Proven** | nagini: proved | critical requirement; module `cart` |
| TypeScript: the subtotal is the exact sum of the prices, for any cart of at most 1000 prices of at most 100000000 cents. (`R4`) | **Proven** | lemmascript: proved | critical requirement; module `cart` |
| TypeScript: a coupon leaves the discounted total rounded down to a whole cent, for subtotals up to 100000000000 cents. (`R5`) | **Proven** | lemmascript: proved | critical requirement; module `cart` |
| TypeScript: shipping is free from 5000 cents and costs 500 cents below that. (`R6`) | **Proven** | lemmascript: proved | critical requirement; module `cart` |
| Both languages accept only 0 to 1000 whole prices from 0 to 100000000 cents and a whole coupon percent from 0 to 100, and refuse the whole request otherwise. Numbers are judged after JSON parsing, which rounds digits beyond double precision. (`R7`) | **Tested** | tests/cart.test.ts and tests/test_cart.py, from one shared case list | normal requirement; module `cart` |
| Python: the amount to pay is the discounted total plus shipping decided on the discounted total, and zero for an empty cart. (`R8`) | **Proven** | nagini: proved | critical requirement; module `cart` |
| TypeScript: the amount to pay is the discounted total plus shipping decided on the discounted total, and zero for an empty cart, for any cart of at most 1000 prices of at most 100000000 cents. (`R9`) | **Proven** | lemmascript: proved | critical requirement; module `cart` |
| Both languages give the same answer, or both refuse, for the same request text. (`R10`) | **Tested** | tests/test_cart.py::test_both_languages_give_the_same_answer | normal requirement; module `cart` |

- **Spec Mutation Score:** `38/38 killed` (0 survived, 0 unviable)
- **Proof Escapes (`assume`/`admit`/`sorry`):** `0`
- **New `// TRUSTED:` Assumptions:** `4`
## Plan

- **Plan state:** `approved`, approved by Chaminda Wijayasundara on 2026-12-29
- **Requirements traced:** `10/10`
- **Independent review:** `claude`
- **Trusted inputs:** `js-number not signed off; python-types not signed off`
- **Assumed, not yet approved:** `none`

Generated from `VERDICT.json` and current evidence; human review belongs to the commit/PR.
