#!/usr/bin/env bash
# Download pinned verification tools into git-ignored .tools/. Idempotent.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
TOOLS="${TOOLS_DIR:-$root/.tools}"
mkdir -p "$TOOLS"

VERUS_TAG="release/0.2026.12.13.c2ee748"
VERUS_FILE="verus-0.2026.12.13.c2ee748-arm64-macos.zip"
VERUS_URL="https://github.com/verus-lang/verus/releases/download/$VERUS_TAG/$VERUS_FILE"
VERUS_DIR="$TOOLS/verus-arm64-macos"

if [ ! -x "$VERUS_DIR/verus" ]; then
  echo "fetching Verus $VERUS_TAG..."
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL --max-time 240 -o "$tmp/verus.zip" "$VERUS_URL"
  unzip -q -o "$tmp/verus.zip" -d "$TOOLS"
  rm -rf "$tmp"
fi

TLA_JAR="$TOOLS/tla2tools.jar"
if [ ! -f "$TLA_JAR" ]; then
  echo "fetching tla2tools.jar v1.8.0..."
  curl -fsSL --max-time 120 -o "$TLA_JAR" "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
fi

"$VERUS_DIR/verus" --version >/dev/null 2>&1 || {
  echo "Verus present but requires rustup toolchain 1.100.1; run: rustup toolchain install 1.100.1-aarch64-apple-darwin --profile minimal" >&2
  exit 1
}

java_bin="${JAVA_HOME:+$JAVA_HOME/bin/java}"
if [ -z "${java_bin:-}" ] || [ ! -x "$java_bin" ]; then
  brew_prefix=$(brew --prefix openjdk@21 2>/dev/null || true)
  java_bin="$brew_prefix/bin/java"
fi
if [ -x "$java_bin" ]; then
  tlc_help=$("$java_bin" -jar "$TLA_JAR" -help 2>&1 || true)
  grep -q "TLC" <<<"$tlc_help" || { echo "tla2tools.jar did not start" >&2; exit 1; }
else
  echo "Java not found; install openjdk@21" >&2
  exit 1
fi

echo "tools ready: Verus $VERUS_TAG, TLA+ tools v1.8.0 in $TOOLS"
