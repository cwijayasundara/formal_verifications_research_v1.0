import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { audit } from "./tcb-audit.mjs";

const script = path.join(path.dirname(fileURLToPath(import.meta.url)), "tcb-audit.mjs");

function makeFixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "tcb-audit-"));
  fs.mkdirSync(path.join(root, "src"), { recursive: true });
  fs.mkdirSync(path.join(root, "python", "prooflab"), { recursive: true });
  fs.mkdirSync(path.join(root, "ts", "src"), { recursive: true });
  fs.mkdirSync(path.join(root, "tests"), { recursive: true });
  fs.mkdirSync(path.join(root, "python", "tests"), { recursive: true });
  fs.mkdirSync(path.join(root, "ts", "test"), { recursive: true });
  fs.writeFileSync(
    path.join(root, "src", "x.rs"),
    [
      "// TRUSTED: rust wrapper justification long enough",
      "// TRUSTED-TEST: tests/x.rs::rust_test",
      "pub fn decode() {",
      "    let _ = 1;",
      "}",
      "",
    ].join("\n"),
  );
  fs.writeFileSync(path.join(root, "tests", "x.rs"), "fn rust_test() {}\n");
  fs.writeFileSync(
    path.join(root, "src", "other.rs"),
    "pub fn other() {\n    let _ = 2;\n}\n",
  );
  fs.writeFileSync(
    path.join(root, "python", "prooflab", "x.py"),
    [
      "# TRUSTED: python wrapper justification long enough",
      "# TRUSTED-TEST: python/tests/test_x.py::test_py",
      "def decode():",
      "    return 1",
      "",
    ].join("\n"),
  );
  fs.writeFileSync(path.join(root, "python", "tests", "test_x.py"), "def test_py():\n    pass\n");
  fs.writeFileSync(
    path.join(root, "ts", "src", "x.ts"),
    [
      "// TRUSTED: typescript wrapper justification long enough",
      "// TRUSTED-TEST: ts/test/x.test.ts::ts_test",
      "export function decode() {",
      "  return 1;",
      "}",
      "",
    ].join("\n"),
  );
  fs.writeFileSync(path.join(root, "ts", "test", "x.test.ts"), "function ts_test() {}\n");
  return root;
}

function runCli(root, args) {
  return execFileSync(process.execPath, [script, "--root", root, ...args], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

test("counts annotations and loc for three languages", () => {
  const root = makeFixture();
  try {
    const report = audit(root);
    assert.equal(report.items.length, 3);
    assert.equal(report.languages.rust.trustedItems, 1);
    assert.equal(report.languages.python.trustedItems, 1);
    assert.equal(report.languages.typescript.trustedItems, 1);
    assert.equal(report.totals.trustedItems, 3);
    assert.equal(report.totals.trustedLoc, 14);
    assert.equal(report.totals.sourceLoc, 17);
    assert.equal(report.totals.trustedRatio, Number((14 / 17).toFixed(6)));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("fails on missing trusted test", () => {
  const root = makeFixture();
  try {
    fs.writeFileSync(
      path.join(root, "src", "x.rs"),
      "// TRUSTED: rust wrapper justification long enough\npub fn decode() {}\n",
    );
    assert.throws(() => audit(root), /missing TRUSTED-TEST/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("fails on missing target function", () => {
  const root = makeFixture();
  try {
    fs.writeFileSync(path.join(root, "tests", "x.rs"), "fn other() {}\n");
    assert.throws(() => audit(root), /TRUSTED-TEST target not found/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("fails on orphan annotation", () => {
  const root = makeFixture();
  try {
    fs.writeFileSync(
      path.join(root, "src", "x.rs"),
      "// TRUSTED: rust wrapper justification long enough\n// TRUSTED-TEST: tests/x.rs::rust_test\n",
    );
    assert.throws(() => audit(root), /not attached to a function/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("write then check round trip", () => {
  const root = makeFixture();
  try {
    fs.mkdirSync(path.join(root, "verification"), { recursive: true });
    runCli(root, ["--write"]);
    assert.equal(fs.existsSync(path.join(root, "verification", "tcb-report.json")), true);
    runCli(root, ["--check"]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("stale report fails check", () => {
  const root = makeFixture();
  try {
    fs.mkdirSync(path.join(root, "verification"), { recursive: true });
    runCli(root, ["--write"]);
    fs.appendFileSync(path.join(root, "ts", "src", "x.ts"), "// extra line\n");
    assert.throws(() => runCli(root, ["--check"]), /stale/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
