#!/usr/bin/env bash
# Measure line coverage and unnoticed code changes for ProofLab's Python and TypeScript core modules.
# Writes reference/evaluation/coverage-gap.json, which sensors.py gap reads. Needs Node 22.18+.
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
venv="$root/.tools/py-venv"
if [ ! -x "$venv/bin/python" ]; then
  python3 -m venv "$venv"
  "$venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$root/reference/python/requirements.txt"
fi
[ -d "$root/reference/ts/node_modules" ] || (cd "$root/reference/ts" && npm ci --no-audit --no-fund)
export PROOFLAB_PYTHON="$venv/bin/python"

python3 "$root/plugins/formal-verification/scripts/test_gap.py" --root "$root/reference" --jobs "${JOBS:-4}" \
  --file python/prooflab/pricing.py --file python/prooflab/auth.py --file python/prooflab/boundary.py \
  --file ts/src/pricing.ts --file ts/src/auth.ts --file ts/src/boundary.ts \
  --tests 'cd python && "$PROOFLAB_PYTHON" -m unittest discover -s tests' \
  --tests 'cd ts && node --test test/*.test.ts' \
  --out "${OUT:-$root/reference/evaluation/coverage-gap.json}"
