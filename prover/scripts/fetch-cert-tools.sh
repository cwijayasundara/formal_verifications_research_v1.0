#!/usr/bin/env bash
# Download the pinned certificate tools into git-ignored .tools/cert. Idempotent.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
prover=$(cd "$here/.." && pwd)
root=$(cd "$prover/.." && pwd)
dest="${PROVER_CERT_TOOLS:-$root/.tools/cert}"
py=python3
[ -x "$root/.tools/py-venv/bin/python" ] && py="$root/.tools/py-venv/bin/python"

# load_tools checks both versions and the SHA-256 of the rule files.
tools_ok() {
  PYTHONPATH="$prover" "$py" -c 'import sys; from proverlib.certificate import load_tools; load_tools(sys.argv[1])' "$dest"
}
if tools_ok 2>/dev/null; then
  echo "certificate tools ready in $dest"
  exit 0
fi

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    cvc5_name=macOS-arm64; cvc5_sha=6958a0816f2dffda05ba1fa576e4614fceeaf58651132c5e5100860f304694de
    ethos_name=macOS-arm64; ethos_sha=676c89c4fefb9ae9d70ca21794c9e2e9f3eaa17548092c6c53f4262280f6cc18 ;;
  Linux-x86_64)
    cvc5_name=Linux-x86_64; cvc5_sha=1627d6a1debbb64d1f7ae3659233d8e14e1ac53db22c1f4e5663da8972ddd6a6
    ethos_name=linux-x86_64; ethos_sha=b275223b2823b30117c9ad8a8080470634d48920c13d5b807f338c919242dcf8 ;;
  Linux-aarch64)
    cvc5_name=Linux-arm64; cvc5_sha=c45433d352b5ca1af8ccbccd222cc2e2fa4e7b0d83a7a86372e02e2d49883f7e
    ethos_name=linux-arm64; ethos_sha=c70e073689ab985086a15d102a136a836dfc6e5b23324be90bd3ee0c3b971165 ;;
  *) echo "fetch-cert-tools: no pinned build for $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
fetch() { # url file expected-sha256
  curl -fsSL --max-time 240 -o "$2" "$1"
  local got; got=$(sha256 "$2")
  [ "$got" = "$3" ] || { echo "fetch-cert-tools: checksum mismatch for $1: got $got" >&2; exit 1; }
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gh=https://github.com/cvc5
echo "fetching cvc5 1.5.0, Ethos 0.3.0 and the CPC rule files..."
fetch "$gh/cvc5/releases/download/cvc5-1.5.0/cvc5-$cvc5_name-static.zip" "$tmp/cvc5.zip" "$cvc5_sha"
fetch "$gh/ethos/releases/download/ethos-0.3.0/ethos-$ethos_name.zip" "$tmp/ethos.zip" "$ethos_sha"
# GitHub can regenerate source archives, so the rule files are pinned by content
# (RULES_SHA256 in certificate.py) and not by the archive's own checksum.
curl -fsSL --max-time 240 -o "$tmp/src.tgz" "$gh/cvc5/archive/refs/tags/cvc5-1.5.0.tar.gz"

mkdir -p "$dest"
unzip -qoj "$tmp/cvc5.zip" '*/bin/cvc5' -d "$dest"
unzip -qoj "$tmp/ethos.zip" ethos -d "$dest"
chmod +x "$dest/cvc5" "$dest/ethos"
mkdir "$tmp/src"
tar xzf "$tmp/src.tgz" -C "$tmp/src" cvc5-cvc5-1.5.0/proofs/eo/cpc
rm -rf "$dest/cpc"
mv "$tmp/src/cvc5-cvc5-1.5.0/proofs/eo/cpc" "$dest/cpc"

tools_ok
echo "certificate tools ready in $dest"
