#!/usr/bin/env bash
# Fast empirical verification loop for the Python parity harness.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
root=$(cd "$reference/.." && pwd)
venv="$root/.tools/py-venv"

if [ ! -x "$venv/bin/python" ]; then
  python3 -m venv "$venv"
  "$venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$reference/python/requirements.txt"
fi

cd "$reference/python"
PYTHONPATH="$reference/python" "$venv/bin/python" -m unittest discover -s tests -p 'test_*.py' -v
