# Python and TypeScript pilot: cart totals

One plan, two languages. The Python service and the TypeScript client must agree on every cent.

| File | What it is |
| --- | --- |
| `src/cart.py`, `src/cart.ts` | The shipped code with its contracts in place, proved with Nagini and LemmaScript + Dafny |
| `src/boundary.py`, `src/boundary.ts` | Request text to cart input: tested, not proved |
| `tests/` | Tests for both languages, one shared case list, and a parity test that sends the same requests to both |
| `verification/cart/PLAN.html` | The plan, its four decisions and its approval |
| `verification/cart/RECEIPT.md` | The computed verdict and what it rests on |
| `verification/cart/proof-hints.json` | Extra assertions for some list examples; the verifier proves each one |

**Verdict: PARTLY PROVEN.** Every proof, example and mutation check passes. The cap is the review rule: both reviewers were Claude models, and two different model families must approve.

**Who decided.** Claude chose the four answers and recorded the approval on the author's instruction, and each reason says so. To change one, open `PLAN.html`, or run `plan.py reopen`; the plan then needs approval again.

**What review added.** The first version proved three functions and passed every check, yet nothing covered the amount to pay, the coupon percent or Python input. Both reviewers found all three gaps; no proof could have.

Check the proofs without changing any files: `bash reference/scripts/polyglot-check.sh`.
