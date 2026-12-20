#!/usr/bin/env bash
# Code mutation check (empirical tests vs injected code faults).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
cd "$reference"

if ! command -v cargo-mutants >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install cargo-mutants
  else
    echo "cargo-mutants not found; install it first" >&2
    exit 1
  fi
fi

rm -rf evaluation/mutants.out
set +e
cargo mutants --file src/auth.rs --file src/pricing.rs --timeout 30 --output evaluation 2>&1 | tee /tmp/prooflab-mutants.log
rc=$?
set -e

python3 - "$reference" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
outcomes = root / "evaluation" / "mutants.out" / "outcomes.json"
if not outcomes.exists():
    print("mutate-code: no outcomes.json produced", file=sys.stderr)
    sys.exit(1)
data = json.loads(outcomes.read_text())
print(
    "code mutation: "
    f"total={data.get('total_mutants', 0)} "
    f"caught={data.get('caught', 0)} "
    f"missed={data.get('missed', 0)} "
    f"timeout={data.get('timeout', 0)} "
    f"unviable={data.get('unviable', 0)}"
)
print("note: cargo-mutants generated 0 mutants for src/pricing.rs (verus! macro); pricing is covered by spec mutation + seeded defects")
PY
# cargo-mutants exits non-zero when mutants are missed; surface summary but let the caller see rc
exit "$rc"
