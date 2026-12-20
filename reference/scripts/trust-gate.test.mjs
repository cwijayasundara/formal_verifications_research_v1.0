import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const script = path.join(here, "trust-gate.mjs");

const PRICING = "use vstd::prelude::*;\nverus! {\npub fn apply_coupon(a: u64) -> u64 { a }\n}\n";
const BOUNDARY = `// TRUSTED: external text parsing sits outside the verified arithmetic core
// TRUSTED-TEST: tests/trusted_boundary.rs::parses_valid_input
pub fn parse(s: &str) -> Option<u64> { s.parse().ok() }
`;
const TESTFILE = `#[test]
fn parses_valid_input() { assert_eq!(1, 1); }
`;

function makeFixture(overrides = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trust-gate-"));
  fs.mkdirSync(path.join(dir, "src"), { recursive: true });
  fs.mkdirSync(path.join(dir, "tests"), { recursive: true });
  fs.mkdirSync(path.join(dir, "verification"), { recursive: true });
  fs.writeFileSync(path.join(dir, "src", "pricing.rs"), overrides.pricing ?? PRICING);
  fs.writeFileSync(path.join(dir, "src", "boundary.rs"), overrides.boundary ?? BOUNDARY);
  fs.writeFileSync(
    path.join(dir, "tests", "trusted_boundary.rs"),
    overrides.tests ?? TESTFILE,
  );
  const hash = crypto
    .createHash("sha256")
    .update(fs.readFileSync(path.join(dir, "src", "pricing.rs")))
    .digest("hex");
  const manifest = {
    verus: [
      {
        path: "src/pricing.rs",
        sha256: overrides.hash ?? hash,
        verified_by: "cargo verus verify",
      },
    ],
  };
  fs.writeFileSync(
    path.join(dir, "verification", "verified-sources.json"),
    JSON.stringify(manifest, null, 2) + "\n",
  );
  return dir;
}

function runGate(dir) {
  return spawnSync(process.execPath, [script, "--root", dir], { encoding: "utf8" });
}

test("clean fixture passes with zero escapes", () => {
  const dir = makeFixture();
  const res = runGate(dir);
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /trust gate: 1 verified sources, 1 trusted boundaries, 0 escapes/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("seeded admit() proof escape fails", () => {
  const dir = makeFixture({ pricing: PRICING + "fn bad() { admit(); }\n" });
  const res = runGate(dir);
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /proof escape/i);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("missing TRUSTED justification or test target fails", () => {
  const noJustification = BOUNDARY.replace(
    "// TRUSTED: external text parsing sits outside the verified arithmetic core",
    "// TRUSTED:",
  );
  const dir1 = makeFixture({ boundary: noJustification });
  const res1 = runGate(dir1);
  assert.notEqual(res1.status, 0);
  assert.match(res1.stderr, /TRUSTED|justification/i);
  fs.rmSync(dir1, { recursive: true, force: true });

  const missingTest = BOUNDARY.replace(
    "// TRUSTED-TEST: tests/trusted_boundary.rs::parses_valid_input\n",
    "",
  );
  const dir2 = makeFixture({ boundary: missingTest });
  const res2 = runGate(dir2);
  assert.notEqual(res2.status, 0);
  assert.match(res2.stderr, /TRUSTED-TEST/i);
  fs.rmSync(dir2, { recursive: true, force: true });
});

test("stale manifest hash fails", () => {
  const dir = makeFixture({ hash: "0".repeat(64) });
  const res = runGate(dir);
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /hash mismatch/i);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("assume() inside a comment is ignored", () => {
  const dir = makeFixture({ pricing: "// assume(1 == 2)\n" + PRICING });
  const res = runGate(dir);
  assert.equal(res.status, 0, res.stderr);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("proof escape in verification sources fails even outside the manifest", () => {
  const dir = makeFixture();
  fs.writeFileSync(
    path.join(dir, "verification", "extra.rs"),
    "pub fn bad() { assume(1 == 1); }\n",
  );
  const res = runGate(dir);
  assert.notEqual(res.status, 0);
  assert.match(res.stderr, /proof escape/i);
  fs.rmSync(dir, { recursive: true, force: true });
});
