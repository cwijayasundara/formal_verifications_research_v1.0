#!/usr/bin/env bash
# Fast empirical verification loop for ProofLab.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
cd "$here/.."

start=$(date +%s)
echo "== cargo fmt --check =="
cargo fmt --check
echo "== cargo clippy -D warnings =="
cargo clippy --all-targets -- -D warnings
echo "== cargo test =="
cargo test
elapsed=$(( $(date +%s) - start ))
echo "verify.sh: ok (${elapsed}s)"
