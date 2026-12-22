#!/usr/bin/env bash
# Verify the same DST seed produces identical hashes in Rust, Python, and TypeScript.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
root=$(cd "$reference/.." && pwd)
venv="$root/.tools/py-venv"

if [ ! -x "$venv/bin/python" ]; then
  echo "cross-language-dst: missing Python venv; run bash reference/scripts/verify-py.sh first" >&2
  exit 1
fi

seed="${DST_SEED:-42}"
steps="${DST_STEPS:-100}"

rust_line=$(bash "$reference/scripts/dst-replay.sh" --seed "$seed" --steps "$steps" | head -n 1)
py_line=$(cd "$reference" && PYTHONPATH="$reference/python" "$venv/bin/python" -m prooflab.dst_replay --seed "$seed" --steps "$steps" | head -n 1)
ts_line=$(cd "$reference/ts" && node src/dstReplay.ts --seed "$seed" --steps "$steps" | head -n 1)

hash_of() {
  sed -E 's/.*trace_hash=([0-9a-f]+).*/\1/'
}
digest_of() {
  sed -E 's/.*final_digest=([0-9a-f]+).*/\1/'
}

rust_hash=$(printf '%s\n' "$rust_line" | hash_of)
py_hash=$(printf '%s\n' "$py_line" | hash_of)
ts_hash=$(printf '%s\n' "$ts_line" | hash_of)
rust_digest=$(printf '%s\n' "$rust_line" | digest_of)
py_digest=$(printf '%s\n' "$py_line" | digest_of)
ts_digest=$(printf '%s\n' "$ts_line" | digest_of)

if [ "$rust_hash" != "$py_hash" ] || [ "$rust_hash" != "$ts_hash" ] || [ "$rust_digest" != "$py_digest" ] || [ "$rust_digest" != "$ts_digest" ]; then
  echo "cross-language DST mismatch:" >&2
  echo "  rust: $rust_line" >&2
  echo "  py:   $py_line" >&2
  echo "  ts:   $ts_line" >&2
  exit 1
fi

echo "cross-language DST: seed=$seed steps=$steps trace_hash=$rust_hash final_digest=$rust_digest (rust=python=ts)"
