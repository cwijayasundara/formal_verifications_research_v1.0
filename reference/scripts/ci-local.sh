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
step bash reference/scripts/verify-py.sh
step bash reference/scripts/verify-ts.sh
step bash prover/scripts/verify-prover.sh
step python3 -m unittest discover -s plugins/formal-verification/scripts/tests
step python3 plugins/formal-verification/tests/test_plugin.py
step python3 plugins/formal-verification/scripts/plan.py --dir reference/verification/plan/pricing boundaries --check
step python3 reference/scripts/plan-pilot.test.py
step python3 reference/scripts/coverage-matrix.test.py
step bash reference/scripts/polyglot-check.sh
step bash reference/scripts/dst-replay.sh --seed 42 --steps 100
step bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000
step bash reference/scripts/cross-language-dst.sh
step node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs
step python3 reference/scripts/sensors.test.py
step python3 reference/scripts/sensors.py run --json
step python3 reference/scripts/sensors.py gap --json
step python3 reference/scripts/eval-scenarios.test.py
step python3 reference/scripts/eval-scenarios.py --check
step node --test reference/scripts/trust-gate.test.mjs
step node reference/scripts/trust-gate.mjs
step node --test reference/scripts/tcb-audit.test.mjs
step node reference/scripts/tcb-audit.mjs --check
step node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md
step bash reference/scripts/run-tlc.sh
step python3 reference/scripts/mutate-spec.py --backend all
step python3 reference/scripts/refute-spot.py
step python3 reference/scripts/eval-layers.py --stage all
step bash reference/scripts/mutate-code.sh
step python3 reference/scripts/sensors.py mutation-report
(
  cd reference
  PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify
)

echo
echo "ci-local: ok"
