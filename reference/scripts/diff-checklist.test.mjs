import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const script = path.join(here, "diff-checklist.mjs");

function run(args) {
  return spawnSync(process.execPath, [script, ...args], { encoding: "utf8" });
}

test("paths matching no trigger return no checklist items", () => {
  const res = run(["unrelated/file.txt"]);
  assert.equal(res.status, 0, res.stderr);
  assert.equal(res.stdout.trim(), "");
});

test("pricing path triggers PRI-1", () => {
  const res = run(["reference/src/pricing.rs"]);
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /PRI-1/);
});

test("auth and pricing paths trigger both items sorted by id", () => {
  const res = run(["reference/src/auth.rs", "reference/src/pricing.rs"]);
  assert.equal(res.status, 0, res.stderr);
  const authIndex = res.stdout.indexOf("AUTH-1");
  const pricingIndex = res.stdout.indexOf("PRI-1");
  assert.ok(authIndex >= 0, "expected AUTH-1");
  assert.ok(pricingIndex >= 0, "expected PRI-1");
  assert.ok(authIndex < pricingIndex, "expected deterministic id sort");
});

function triggeredIds(file) {
  const res = run(["--json", file]);
  assert.equal(res.status, 0, res.stderr);
  return JSON.parse(res.stdout).map((item) => item.id);
}

test("test files and legacy files trigger TEST-2", () => {
  const files = [
    "reference/tests/differential.rs",
    "reference/python/tests/test_pricing_properties.py",
    "reference/scenarios/order_payment/test_local.py",
    "reference/scripts/sensors.test.py",
    "reference/ts/test/pricing.property.test.ts",
    "reference/polyglot/tests/cart.test.ts",
    "src/cart.spec.ts",
    "src/cart_test.py",
    "reference/src/pricing_legacy.rs",
    "reference/python/prooflab/pricing_legacy.py",
    "reference/ts/src/pricingLegacy.ts",
  ];
  for (const file of files) {
    assert.ok(triggeredIds(file).includes("TEST-2"), `expected TEST-2 for ${file}`);
  }
});

test("production and documentation files do not trigger TEST-2", () => {
  for (const file of ["reference/src/pricing.rs", "reference/ts/src/pricing.ts", "README.md"]) {
    assert.ok(!triggeredIds(file).includes("TEST-2"), `unexpected TEST-2 for ${file}`);
  }
});

test("--json returns items with id, check, origin", () => {
  const res = run(["--json", "reference/src/pricing.rs"]);
  assert.equal(res.status, 0, res.stderr);
  const items = JSON.parse(res.stdout);
  assert.ok(Array.isArray(items));
  assert.ok(items.length > 0);
  for (const item of items) {
    assert.equal(typeof item.id, "string");
    assert.equal(typeof item.check, "string");
    assert.equal(typeof item.origin, "string");
  }
  assert.ok(items.some((item) => item.id === "PRI-1"));
  assert.ok(items.every((item, i) => i === 0 || items[i - 1].id <= item.id));
});
