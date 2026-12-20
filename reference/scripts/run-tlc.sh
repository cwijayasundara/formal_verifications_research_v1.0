#!/usr/bin/env bash
# Run TLC on AuthToken.tla and dump the reachable state graph for trace replay.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
root=$(cd "$reference/.." && pwd)
jar="${TLA_JAR:-$root/.tools/tla2tools.jar}"

java_bin=""
if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
  java_bin="$JAVA_HOME/bin/java"
else
  for candidate in \
    "$(brew --prefix openjdk@21 2>/dev/null || true)/bin/java" \
    "$(brew --prefix openjdk 2>/dev/null || true)/bin/java"; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
      java_bin="$candidate"
      break
    fi
  done
fi
if [ -z "$java_bin" ]; then
  echo "Java not found; install openjdk@21 or set JAVA_HOME" >&2
  exit 1
fi
if [ ! -f "$jar" ]; then
  echo "tla2tools.jar missing; run reference/scripts/fetch-tools.sh" >&2
  exit 1
fi

cd "$reference"
out=$(mktemp)
trap 'rm -f "$out"' EXIT
set +e
"$java_bin" -jar "$jar" -config verification/tla/AuthToken.cfg \
  -dump dot,actionlabels verification/tla/AuthToken.dot \
  verification/tla/AuthToken.tla > "$out" 2>&1
rc=$?
set -e
grep -E "states generated|distinct states|states left on queue|depth of the complete|Invariant|Error:" "$out" || true
if [ "$rc" -ne 0 ] || grep -qE "Error:|Invariant .* is violated" "$out"; then
  echo "TLC failed" >&2
  exit 1
fi
if ! grep -q "states left on queue" "$out"; then
  echo "TLC output did not report completion" >&2
  exit 1
fi
echo "tlc: ok"
