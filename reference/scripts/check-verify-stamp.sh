#!/usr/bin/env bash
# Phase 0 commit verification stamp gate.
# Modes: off | observe | enforce (default observe).
# Input: commit message from COMMIT_MSG_FILE or stdin.
set -uo pipefail

MODE="${MODE:-observe}"
SESSION_ID="${SESSION_ID:-default}"
STATE_DIR="${BLOCK_STATE_DIR:-$(cd "$(dirname "$0")" && pwd)/.stamp-state}"
STATE_FILE="$STATE_DIR/blocks-$SESSION_ID"

if [ -n "${COMMIT_MSG_FILE:-}" ] && [ -f "$COMMIT_MSG_FILE" ]; then
  msg=$(cat "$COMMIT_MSG_FILE")
else
  msg=$(cat)
fi

if [ "$MODE" = "off" ]; then
  rm -f "$STATE_FILE"
  exit 0
fi

# Last Verified-By trailer wins; keys are case-insensitive.
stamp=$(printf '%s\n' "$msg" | grep -iE '^[[:space:]]*Verified-By:[[:space:]]*' | tail -n 1 | sed -E 's/^[[:space:]]*[Vv]erified-[Bb]y:[[:space:]]*//' | tr -d '\r' | sed -E 's/^[[:space:]]+|[[:space:]]+$//g')
stamp_lc=$(printf '%s' "$stamp" | tr '[:upper:]' '[:lower:]')

reason=$(printf '%s\n' "$msg" | grep -iE '^[[:space:]]*Verification-Skip-Reason:[[:space:]]*' | tail -n 1 | sed -E 's/^[[:space:]]*[Vv]erification-[Ss]kip-[Rr]eason:[[:space:]]*//' | tr -d '\r' | sed -E 's/^[[:space:]]+|[[:space:]]+$//g')

block_reason=""
if [ -z "$stamp" ]; then
  block_reason="missing Verified-By trailer"
elif [ "$stamp_lc" = "none" ] && [ -z "$reason" ]; then
  block_reason="Verified-By: none requires Verification-Skip-Reason"
fi

if [ -z "$block_reason" ]; then
  rm -f "$STATE_FILE"
  exit 0
fi

if [ "$MODE" = "observe" ]; then
  echo "WOULD_BLOCK: $block_reason (observe mode; commit allowed)"
  exit 0
fi

# enforce mode
mkdir -p "$STATE_DIR"
count=0
if [ -f "$STATE_FILE" ]; then
  count=$(cat "$STATE_FILE" 2>/dev/null || echo 0)
  case "$count" in ''|*[!0-9]*) count=0 ;; esac
fi

if [ "$count" -ge 2 ]; then
  echo "ESCAPE_HATCH: allowed after two consecutive blocks in session $SESSION_ID ($block_reason)" >&2
  rm -f "$STATE_FILE"
  exit 0
fi

count=$((count + 1))
printf '%s' "$count" > "$STATE_FILE"
echo "BLOCKED: $block_reason (session $SESSION_ID, consecutive blocks: $count/2)" >&2
exit 1
