#!/usr/bin/env bash
# Prove the Python and TypeScript cart pilot in a scratch copy, so the working tree stays unchanged.
# Needs: python3 plugins/formal-verification/scripts/fetch_provers.py --root . --yes, Java 11+, Node 22+.
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$root/reference/polyglot/." "$work/"
PYTHONPATH="$root/plugins/formal-verification/runtime" \
  python3 "$root/plugins/formal-verification/scripts/prove.py" --root "$work" --name cart \
  --tools "$root/.tools/polyglot" --jobs "${JOBS:-4}" \
  --tests "python3 -m unittest tests/test_cart.py" --tests "node --test tests/cart.test.ts"
echo "polyglot-check: ok"
