#!/usr/bin/env bash
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
script="$here/check-verify-stamp.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
passed=0
failed=0

run_case() {
  local name="$1" expected_rc="$2" expect_text="$3" mode="$4" session="$5" msg="$6"
  local out rc
  out=$(printf '%s' "$msg" | MODE="$mode" SESSION_ID="$session" BLOCK_STATE_DIR="$tmp/$session" bash "$script" 2>&1)
  rc=$?
  if [ "$rc" -eq "$expected_rc" ] && { [ -z "$expect_text" ] || grep -qF -- "$expect_text" <<<"$out"; }; then
    passed=$((passed + 1))
    echo "ok - $name"
  else
    failed=$((failed + 1))
    echo "not ok - $name (rc=$rc expected=$expected_rc) output: $out"
  fi
}

# 1. enforce + missing trailer -> block
run_case "enforce blocks missing stamp" 1 "missing Verified-By" enforce s1 "fix: x"

# 2. enforce + valid trailer -> pass
run_case "enforce accepts valid stamp" 0 "" enforce s2 "fix: x

Verified-By: unit-tests"

# 3. observe + missing trailer -> exit 0 with WOULD_BLOCK
run_case "observe logs would-block" 0 "WOULD_BLOCK" observe s3 "fix: x"

# 4. enforce + none without reason -> block
run_case "none requires skip reason" 1 "Verification-Skip-Reason" enforce s4 "fix: x

Verified-By: none"

# 5. enforce + none with reason -> pass
run_case "none with reason passes" 0 "" enforce s5 "fix: x

Verified-By: none
Verification-Skip-Reason: spike"

# 6. off + missing trailer -> pass, no block message
out=$(printf 'fix: x' | MODE=off SESSION_ID=s6 BLOCK_STATE_DIR="$tmp/s6" bash "$script" 2>&1)
rc=$?
if [ "$rc" -eq 0 ] && ! grep -qE 'WOULD_BLOCK|ESCAPE_HATCH' <<<"$out"; then
  passed=$((passed + 1)); echo "ok - off mode passes without block"
else
  failed=$((failed + 1)); echo "not ok - off mode passes without block (rc=$rc) output: $out"
fi

# 7. escape hatch after two consecutive blocks in one session
rc1=$(printf 'fix: x' | MODE=enforce SESSION_ID=s7 BLOCK_STATE_DIR="$tmp/s7" bash "$script" >/dev/null 2>&1; echo $?)
rc2=$(printf 'fix: x' | MODE=enforce SESSION_ID=s7 BLOCK_STATE_DIR="$tmp/s7" bash "$script" >/dev/null 2>&1; echo $?)
out3=$(printf 'fix: x' | MODE=enforce SESSION_ID=s7 BLOCK_STATE_DIR="$tmp/s7" bash "$script" 2>&1); rc3=$?
rc4=$(printf 'fix: x' | MODE=enforce SESSION_ID=s7 BLOCK_STATE_DIR="$tmp/s7" bash "$script" >/dev/null 2>&1; echo $?)
if [ "$rc1" -eq 1 ] && [ "$rc2" -eq 1 ] && [ "$rc3" -eq 0 ] && grep -qF "ESCAPE_HATCH" <<<"$out3" && [ "$rc4" -eq 1 ]; then
  passed=$((passed + 1)); echo "ok - escape hatch after two blocks resets session"
else
  failed=$((failed + 1)); echo "not ok - escape hatch (rc1=$rc1 rc2=$rc2 rc3=$rc3 rc4=$rc4) out3=$out3"
fi

echo "stamp-gate tests: $passed/7 passed"
[ "$failed" -eq 0 ]
