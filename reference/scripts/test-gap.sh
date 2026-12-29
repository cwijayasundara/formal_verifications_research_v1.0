#!/usr/bin/env bash
# Measure line coverage and unnoticed code changes for ProofLab's Python and TypeScript core modules.
# Each file is measured with the tests nearest to it, not the whole suite.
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

parts=$(mktemp -d)
trap 'rm -rf "$parts"' EXIT
measure() { # name, tests, files...
  local name=$1 tests=$2 files=()
  shift 2
  for f in "$@"; do files+=(--file "$f"); done
  python3 "$root/plugins/formal-verification/scripts/test_gap.py" --root "$root/reference" --jobs "${JOBS:-4}" \
    "${files[@]}" --tests "$tests" --out "$parts/$name.json"
}
measure 1 'cd python && "$PROOFLAB_PYTHON" -m unittest discover -s tests' \
  python/prooflab/pricing.py python/prooflab/auth.py python/prooflab/boundary.py
measure 2 'cd ts && node --test test/pricing.property.test.ts' ts/src/pricing.ts
measure 3 'cd ts && node --test test/auth.test.ts' ts/src/auth.ts
measure 4 'cd ts && node --test test/boundary.test.ts' ts/src/boundary.ts

python3 - "$parts" "${OUT:-$root/reference/evaluation/coverage-gap.json}" <<'PY'
import json, pathlib, sys
parts = [json.loads(p.read_text()) for p in sorted(pathlib.Path(sys.argv[1]).glob("*.json"))]
whole = {**parts[0]}
for key in ("commands", "files", "survivors"):
    whole[key] = [x for p in parts for x in p[key]]
whole["source_hashes"] = {k: v for p in parts for k, v in p["source_hashes"].items()}
pathlib.Path(sys.argv[2]).write_text(json.dumps(whole, indent=2) + "\n")
PY
