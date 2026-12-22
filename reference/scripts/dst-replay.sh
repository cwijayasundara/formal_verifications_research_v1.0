#!/usr/bin/env bash
# Replay a deterministic DST scenario from a single integer seed.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
cd "$reference"

exec cargo run --quiet --bin dst-replay -- "$@"
