# ProofLab Project Instructions

This repository contains the formal-verification research package, the ProofLab reference implementation (`reference/`), and the white paper.

- Read `REVIEW.md` before reviewing or changing code. It defines severity tags and diff-triggered checks.
- Run verification before claiming completion:
  - Fast empirical loop: `bash reference/scripts/verify.sh`
  - Formal checks (after `bash reference/scripts/fetch-tools.sh`):
    - `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify`
    - `bash reference/scripts/run-tlc.sh`
  - Full local CI: `bash reference/scripts/ci-local.sh`
- Follow the verify skill at `.pi/skills/verify/SKILL.md`: fix failing checks locally for at most **3 rounds**; after round 3 stop and escalate with the exact command, output, and a hypothesis.
- Never skip tests, add arbitrary sleeps, or blind-retry flaky tests. Fix the root cause or delete the test and document why.
- Formal proofs and trusted-boundary rules live in `reference/`. Do not add `assume`/`admit`/`sorry`/`external_body` escapes or new `// TRUSTED:` assumptions without an empirical test and human approval.
