#!/usr/bin/env node
import fs from "node:fs";

const ALLOWED = new Set(["Proven", "Tested", "Trusted", "Not applicable"]);

function fail(message) {
  console.error(`receipt invalid: ${message}`);
  process.exit(1);
}

const file = process.argv[2];
if (!file) fail("usage: check-receipt.mjs <file.md>");
if (!fs.existsSync(file)) fail(`file not found: ${file}`);

const text = fs.readFileSync(file, "utf8");
const lines = text.split(/\r?\n/);

if (!/^##\s+Verification Receipt\s*$/m.test(text)) fail("missing '## Verification Receipt' header");
if (!/\*\*Commit:\*\*/.test(text)) fail("missing **Commit:** line");
if (!/\*\*Verified-By:\*\*/.test(text)) fail("missing **Verified-By:** line");
if (!/Spec Mutation Score:/.test(text)) fail("missing 'Spec Mutation Score:' line");
if (!/Proof Escapes/.test(text)) fail("missing 'Proof Escapes' line");
if (!/New .*TRUSTED.*Assumptions:/.test(text)) fail("missing 'New // TRUSTED: Assumptions' line");

const headerIndex = lines.findIndex(
  (line) => line.includes("Requirement / Behavior") && line.includes("Status"),
);
if (headerIndex < 0) fail("missing verification table header");

let sepIndex = headerIndex + 1;
while (sepIndex < lines.length && lines[sepIndex].trim() === "") sepIndex += 1;
if (!/^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[sepIndex] || "")) {
  fail("missing markdown table separator");
}

let rows = 0;
for (let i = sepIndex + 1; i < lines.length; i += 1) {
  const raw = lines[i].trim();
  if (!raw.startsWith("|")) break;
  const cells = raw.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  if (cells.length !== 4) fail(`table row must have 4 cells: ${raw}`);
  const status = cells[1].replace(/\*\*/g, "").replace(/`/g, "").trim();
  if (!ALLOWED.has(status)) fail(`invalid status '${status}' in row: ${raw}`);
  rows += 1;
}
if (rows === 0) fail("verification table has no requirement rows");

console.log(`receipt valid: ${rows} requirements`);
