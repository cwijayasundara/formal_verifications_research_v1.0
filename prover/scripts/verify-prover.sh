#!/usr/bin/env bash
# Verification loop for the polyglot contract prover.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
prover=$(cd "$here/.." && pwd)
root=$(cd "$prover/.." && pwd)

if [ -x "$root/.tools/py-venv/bin/python" ]; then
  py="$root/.tools/py-venv/bin/python"
else
  py=python3
fi

cd "$prover/ts"
if [ ! -d node_modules ]; then
  npm ci --no-audit --no-fund
fi

bash "$here/fetch-cert-tools.sh"

cd "$root"
PYTHONPATH="$prover" "$py" -m unittest discover -s "$prover/tests" -p 'test_*.py' -v

PYTHONPATH="$prover" "$py" "$prover/proofcheck.py" "$prover/examples/python/pricing.py" --no-cache --json > /tmp/proofcheck-py-clean.json
PYTHONPATH="$prover" "$py" "$prover/proofcheck.py" "$prover/examples/ts/pricing.ts" --no-cache --json > /tmp/proofcheck-ts-clean.json

set +e
PYTHONPATH="$prover" "$py" "$prover/proofcheck.py" "$prover/examples/python/buggy_pricing.py" --no-cache --json > /tmp/proofcheck-py-buggy.json
py_rc=$?
PYTHONPATH="$prover" "$py" "$prover/proofcheck.py" "$prover/examples/ts/buggy_pricing.ts" --no-cache --json > /tmp/proofcheck-ts-buggy.json
ts_rc=$?
set -e

if [ "$py_rc" -ne 1 ] || [ "$ts_rc" -ne 1 ]; then
  echo "verify-prover: expected buggy fixtures to exit 1 (py=$py_rc ts=$ts_rc)" >&2
  exit 1
fi

"$py" - <<'PY'
import json
for path, need in [("/tmp/proofcheck-py-buggy.json", 3), ("/tmp/proofcheck-ts-buggy.json", 3)]:
    data = json.load(open(path))
    assert data["summary"]["counterexample"] == need, (path, data["summary"])
    assert data["summary"]["proved"] == 0, (path, data["summary"])
PY

echo "verify-prover: ok"
