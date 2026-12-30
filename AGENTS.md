# ProofLab Project Instructions

This repository contains the formal-verification research package, the ProofLab reference implementation (`reference/`), and the white paper.

- Read `REVIEW.md` before reviewing or changing code. It defines severity tags and diff-triggered checks.
- Run verification before claiming completion, but only the checks for what changed. Don't rerun a check that passed if nothing it covers has changed since:
  - Changed plugin code: the test files beside it. Changed `reference/` code: the fast loop. Changed verified sources, proofs or models: the formal checks too. Docs only: no test run.
  - Full local CI: once, just before merging, and not at the end of each task or step. This overrides any skill that asks for it more often.
  - Mutation runs, evaluations and anything that calls a live model: only when asked for, or when `REVIEW.md` requires it for the diff.
  - Fast empirical loop: `bash reference/scripts/verify.sh`
  - Formal checks (after `bash reference/scripts/fetch-tools.sh`):
    - `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify`
    - `bash reference/scripts/run-tlc.sh`
  - Full local CI: `bash reference/scripts/ci-local.sh`
- Follow the verify skill at `.pi/skills/verify/SKILL.md`: fix failing checks locally for at most **3 rounds**; after round 3 stop and escalate with the exact command, output, and a hypothesis.
- Never skip tests, add arbitrary sleeps, or blind-retry flaky tests. Fix the root cause or delete the test and document why.
- Formal proofs and trusted-boundary rules live in `reference/`. Do not add `assume`/`admit`/`sorry`/`external_body` escapes or new `// TRUSTED:` assumptions without an empirical test and human approval.

## Pace
- Fit the process to the task. For a small change (a fix, a tweak, docs, config: roughly up to 3 files and no new design), just do it: no brainstorming, spec, plan file, worktree or subagent review. This is the owner's instruction and overrides the Superpowers skills. Use the full workflow for new features and design changes.
- Merge and push: push, give the PR or run link, and stop. Don't wait for or poll CI unless asked to.
