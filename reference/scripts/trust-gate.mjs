#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const defaultRoot = path.resolve(here, "..");

function fail(message) {
  console.error(`trust gate failed: ${message}`);
  process.exit(1);
}

let root = defaultRoot;
const rootIndex = process.argv.indexOf("--root");
if (rootIndex >= 0) {
  if (!process.argv[rootIndex + 1]) fail("--root requires a directory");
  root = path.resolve(process.argv[rootIndex + 1]);
}

const manifestPath = path.join(root, "verification", "verified-sources.json");
if (!fs.existsSync(manifestPath)) fail(`manifest not found: ${manifestPath}`);
let manifest;
try {
  manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
} catch (error) {
  fail(`manifest is not valid JSON: ${error.message}`);
}
const sources = manifest.verus || [];
if (sources.length === 0) fail("manifest lists no verified sources");

function sha256File(file) {
  return crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
}

function stripForEscapes(text) {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/[^\n]*/g, "")
    .replace(/"(?:\\.|[^"\\])*"/g, '""')
    .replace(/'(?:\\.|[^'\\])'/g, "''");
}

const ESCAPE_PATTERNS = [
  { name: "assume(", re: /\bassume\s*\(/ },
  { name: "admit(", re: /\badmit\s*\(/ },
  { name: "sorry", re: /\bsorry\b/ },
  { name: "axiom", re: /\baxiom\b/ },
  { name: "external_body", re: /\bexternal_body\b/ },
  { name: "unsafe", re: /\bunsafe\b/ },
];

for (const entry of sources) {
  if (!entry.path || !entry.sha256) fail("manifest entry missing path or sha256");
  const file = path.join(root, entry.path);
  if (!fs.existsSync(file)) fail(`hash mismatch: verified source missing ${entry.path}`);
  const actual = sha256File(file);
  if (actual !== entry.sha256) {
    fail(`hash mismatch: ${entry.path} (recorded ${entry.sha256}, actual ${actual})`);
  }
}

function walkRs(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walkRs(full, out);
    else if (entry.isFile() && entry.name.endsWith(".rs")) out.push(full);
  }
  return out;
}

const scanRoots = [path.join(root, "src"), path.join(root, "verification")];
for (const dir of scanRoots) {
  for (const file of walkRs(dir)) {
    const rel = path.relative(root, file);
    const stripped = stripForEscapes(fs.readFileSync(file, "utf8"));
    for (const pattern of ESCAPE_PATTERNS) {
      const match = stripped.match(pattern.re);
      if (match) fail(`proof escape in ${rel}: ${pattern.name}`);
    }
  }
}

let trustedCount = 0;
for (const file of walkRs(path.join(root, "src"))) {
  const rel = path.relative(root, file);
  const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const m = lines[i].match(/\/\/\s*TRUSTED:\s*(.*)$/);
    if (!m) continue;
    const justification = m[1].trim();
    if (justification.length < 20) {
      fail(`trusted boundary missing justification in ${rel}:${i + 1}`);
    }
    let testSpec = null;
    for (let j = i + 1; j <= Math.min(i + 2, lines.length - 1); j += 1) {
      const tm = lines[j].match(/\/\/\s*TRUSTED-TEST:\s*([^\s:]+)::(\w+)/);
      if (tm) {
        testSpec = { path: tm[1], fn: tm[2] };
        break;
      }
    }
    if (!testSpec) {
      fail(`trusted boundary missing TRUSTED-TEST in ${rel}:${i + 1}`);
    }
    const testFile = path.join(root, testSpec.path);
    if (!fs.existsSync(testFile)) {
      fail(`TRUSTED-TEST target file not found: ${testSpec.path}`);
    }
    const testText = fs.readFileSync(testFile, "utf8");
    const fnRe = new RegExp(`\\bfn\\s+${testSpec.fn}\\s*\\(`);
    if (!fnRe.test(testText)) {
      fail(`TRUSTED-TEST target not found: ${testSpec.path}::${testSpec.fn}`);
    }
    trustedCount += 1;
  }
}

console.log(
  `trust gate: ${sources.length} verified sources, ${trustedCount} trusted boundaries, 0 escapes`,
);
