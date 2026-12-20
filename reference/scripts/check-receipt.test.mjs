import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const script = path.join(here, "check-receipt.mjs");

const valid = `# PR Verification Receipt

## Verification Receipt

**Commit:** \`abc1234\`
**Verified-By:** \`verify-skill, verus-proof, trust-gate\`
**Mode:** \`observe\`

| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |
| --- | --- | --- | --- |
| Coupon applied before shipping cutoff | **Proven** | \`src/pricing.rs\` | Verus |
| Parser rejects malformed rules | **Tested** | \`tests/trusted_boundary.rs\` | trust boundary |
| Clock input | **Trusted** | \`tests/trusted_boundary.rs\` | external |
| Latency target | **Not applicable** | — | outside spec |

- **Spec Mutation Score:** 6/6 killed
- **Proof Escapes (\`assume\`/\`admit\`/\`sorry\`):** 0
- **New \`// TRUSTED:\` Assumptions:** 2
`;

function check(content) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "receipt-"));
  const file = path.join(dir, "receipt.md");
  fs.writeFileSync(file, content);
  try {
    return spawnSync(process.execPath, [script, file], { encoding: "utf8" });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

test("valid receipt passes", () => {
  const res = check(valid);
  assert.equal(res.status, 0, res.stderr);
});

test("missing receipt header fails", () => {
  const res = check(valid.replace("## Verification Receipt", "## Receipt"));
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /Verification Receipt/);
});

test("invalid status fails", () => {
  const res = check(valid.replace("**Tested**", "**Verified**"));
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /status/i);
});

test("missing Verified-By fails", () => {
  const res = check(valid.replace("**Verified-By:** `verify-skill, verus-proof, trust-gate`\n", ""));
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /Verified-By/);
});
