#!/usr/bin/env bash
# Local mirror of the verification CI workflow.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
log="$root/reference/RESULTS-ci.log"
exec > >(tee "$log") 2>&1

step() {
  echo
  echo "== $* =="
  "$@"
}

step bash reference/scripts/check-verify-stamp.test.sh
step bash reference/scripts/verify.sh
step node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs
step node --test reference/scripts/trust-gate.test.mjs
step node reference/scripts/trust-gate.mjs
step node --test reference/scripts/tcb-audit.test.mjs
step node reference/scripts/tcb-audit.mjs --check
step node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md
step bash reference/scripts/run-tlc.sh
step python3 reference/scripts/mutate-spec.py --backend all
step python3 reference/scripts/eval-layers.py --stage all
step bash reference/scripts/mutate-code.sh
(
  cd reference
  PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify
)

echo
echo "ci-local: ok"
