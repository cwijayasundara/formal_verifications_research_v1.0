#!/usr/bin/env bash
# Run Verus verification, then record SHA-256 of the exact verified source.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
root=$(cd "$reference/.." && pwd)

cd "$reference"
PATH="$root/.tools/verus-arm64-macos:$PATH" cargo verus verify

python3 - "$reference" <<'PY'
import hashlib
import json
import pathlib
import sys

reference = pathlib.Path(sys.argv[1])
target = reference / "src" / "pricing.rs"
digest = hashlib.sha256(target.read_bytes()).hexdigest()
manifest = {
    "verus": [
        {
            "path": "src/pricing.rs",
            "sha256": digest,
            "verified_by": "cargo verus verify",
        }
    ]
}
out = reference / "verification" / "verified-sources.json"
out.write_text(json.dumps(manifest, indent=2) + "\n")
print(f"recorded verified-source hash: {digest} ({out.relative_to(reference)})")
PY
