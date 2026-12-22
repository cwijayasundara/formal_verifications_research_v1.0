#!/usr/bin/env bash
# Fast empirical verification loop for the TypeScript parity harness.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
cd "$reference/ts"

if [ ! -d node_modules ]; then
  npm ci --no-audit --no-fund
fi

npm run --silent typecheck
npm test --silent
