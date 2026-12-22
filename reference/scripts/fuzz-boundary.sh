#!/usr/bin/env bash
# Deterministic seeded fuzzer for the boundary parsers.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
cd "$reference"

exec cargo run --quiet --bin fuzz-boundary -- "$@"
