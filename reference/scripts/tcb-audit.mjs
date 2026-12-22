#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const defaultRoot = path.resolve(here, "..");

const LANGUAGES = [
  {
    name: "rust",
    dir: "src",
    ext: ".rs",
    comment: "//",
    trustRe: /^\s*\/\/\s*TRUSTED:\s*(.*)$/,
    testRe: /^\s*\/\/\s*TRUSTED-TEST:\s*([^\s:]+)::(\w+)/,
    fnStartRe: /^\s*(?:pub\s+)?(?:async\s+)?fn\s+\w+\s*\(/,
  },
  {
    name: "python",
    dir: "python/prooflab",
    ext: ".py",
    comment: "#",
    trustRe: /^\s*#\s*TRUSTED:\s*(.*)$/,
    testRe: /^\s*#\s*TRUSTED-TEST:\s*([^\s:]+)::(\w+)/,
    fnStartRe: /^\s*(?:async\s+)?def\s+\w+\s*\(/,
  },
  {
    name: "typescript",
    dir: "ts/src",
    ext: ".ts",
    comment: "//",
    trustRe: /^\s*\/\/\s*TRUSTED:\s*(.*)$/,
    testRe: /^\s*\/\/\s*TRUSTED-TEST:\s*([^\s:]+)::(\w+)/,
    fnStartRe: /^\s*(?:export\s+)?(?:async\s+)?function\s+\w+\s*\(/,
  },
];

function walkFiles(dir, ext, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walkFiles(full, ext, out);
    else if (entry.isFile() && entry.name.endsWith(ext)) out.push(full);
  }
  return out;
}

function nonBlankCount(lines, start, endInclusive) {
  let count = 0;
  for (let i = start; i <= endInclusive && i < lines.length; i += 1) {
    if (lines[i].trim() !== "") count += 1;
  }
  return count;
}

function stripBraceNoise(line) {
  return line
    .replace(/\/\/.*$/g, "")
    .replace(/"(?:\\.|[^"\\])*"/g, '""')
    .replace(/'(?:\\.|[^'\\])'/g, "''");
}

function findBlockEnd(lang, lines, fnIndex) {
  if (lang.name === "python") {
    const defLine = lines[fnIndex];
    const defIndent = defLine.match(/^\s*/)[0].length;
    let end = fnIndex;
    for (let i = fnIndex + 1; i < lines.length; i += 1) {
      if (lines[i].trim() === "") continue;
      const indent = lines[i].match(/^\s*/)[0].length;
      if (indent <= defIndent) break;
      end = i;
    }
    return end;
  }
  let depth = 0;
  let started = false;
  for (let i = fnIndex; i < lines.length; i += 1) {
    const stripped = stripBraceNoise(lines[i]);
    for (const ch of stripped) {
      if (ch === "{") {
        depth += 1;
        started = true;
      } else if (ch === "}") {
        depth -= 1;
      }
    }
    if (started && depth === 0) return i;
  }
  return lines.length - 1;
}

function ratio(trustedLoc, sourceLoc) {
  return sourceLoc === 0 ? 0 : Number((trustedLoc / sourceLoc).toFixed(6));
}

export function audit(root) {
  const items = [];
  const languages = {};

  for (const lang of LANGUAGES) {
    const files = walkFiles(path.join(root, lang.dir), lang.ext)
      .map((file) => path.relative(root, file).split(path.sep).join("/"))
      .sort();
    let trustedItems = 0;
    let trustedLoc = 0;
    let sourceLoc = 0;

    for (const rel of files) {
      const text = fs.readFileSync(path.join(root, rel), "utf8");
      const lines = text.split(/\r?\n/);
      sourceLoc += lines.filter((line) => line.trim() !== "").length;

      for (let i = 0; i < lines.length; i += 1) {
        const match = lines[i].match(lang.trustRe);
        if (!match) continue;
        const justification = match[1].trim();
        if (justification.length < 20) {
          throw new Error(`trusted boundary missing justification in ${rel}:${i + 1}`);
        }

        let testSpec = null;
        for (let j = i + 1; j <= Math.min(i + 2, lines.length - 1); j += 1) {
          const tm = lines[j].match(lang.testRe);
          if (tm) {
            testSpec = { path: tm[1], fn: tm[2] };
            break;
          }
        }
        if (!testSpec) {
          throw new Error(`trusted boundary missing TRUSTED-TEST in ${rel}:${i + 1}`);
        }
        const testFile = path.join(root, testSpec.path);
        if (!fs.existsSync(testFile)) {
          throw new Error(`TRUSTED-TEST target file not found: ${testSpec.path}`);
        }
        const testText = fs.readFileSync(testFile, "utf8");
        const fnRe = new RegExp(`\\b(?:fn|def|function)\\s+${testSpec.fn}\\s*\\(`);
        if (!fnRe.test(testText)) {
          throw new Error(`TRUSTED-TEST target not found: ${testSpec.path}::${testSpec.fn}`);
        }

        let fnIndex = -1;
        for (let j = i + 1; j < lines.length; j += 1) {
          const trimmed = lines[j].trim();
          if (trimmed === "" || trimmed.startsWith(lang.comment)) continue;
          if (lang.fnStartRe.test(lines[j])) {
            fnIndex = j;
          }
          break;
        }
        if (fnIndex === -1) {
          throw new Error(`TRUSTED annotation not attached to a function in ${rel}:${i + 1}`);
        }

        const endIndex = findBlockEnd(lang, lines, fnIndex);
        const loc = nonBlankCount(lines, i, endIndex);
        trustedItems += 1;
        trustedLoc += loc;
        items.push({
          language: lang.name,
          file: rel,
          line: i + 1,
          justification,
          test: `${testSpec.path}::${testSpec.fn}`,
          trustedLoc: loc,
        });
      }
    }

    languages[lang.name] = {
      files,
      trustedItems,
      trustedLoc,
      sourceLoc,
      trustedRatio: ratio(trustedLoc, sourceLoc),
    };
  }

  const totals = {
    trustedItems: LANGUAGES.reduce((sum, l) => sum + languages[l.name].trustedItems, 0),
    trustedLoc: LANGUAGES.reduce((sum, l) => sum + languages[l.name].trustedLoc, 0),
    sourceLoc: LANGUAGES.reduce((sum, l) => sum + languages[l.name].sourceLoc, 0),
  };
  totals.trustedRatio = ratio(totals.trustedLoc, totals.sourceLoc);

  const order = new Map(LANGUAGES.map((l, idx) => [l.name, idx]));
  items.sort(
    (a, b) =>
      order.get(a.language) - order.get(b.language) ||
      a.file.localeCompare(b.file) ||
      a.line - b.line,
  );

  return {
    schema: "prooflab.tcb-report.v1",
    definitions: {
      sourceLoc: "non-blank physical lines in scanned sources",
      trustedLoc: "non-blank lines from the TRUSTED annotation through the end of the annotated function",
    },
    languages,
    totals,
    items,
  };
}

function main() {
  const args = process.argv.slice(2);
  let root = defaultRoot;
  let write = false;
  let check = false;
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (arg === "--root") {
      if (!args[i + 1]) throw new Error("--root requires a directory");
      root = path.resolve(args[i + 1]);
      i += 1;
    } else if (arg === "--write") {
      write = true;
    } else if (arg === "--check") {
      check = true;
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }
  if (write && check) throw new Error("--write and --check are mutually exclusive");

  const report = audit(root);
  const reportPath = path.join(root, "verification", "tcb-report.json");
  const serialized = JSON.stringify(report, null, 2) + "\n";
  const summary = `tcb audit: items=${report.totals.trustedItems} trustedLoc=${report.totals.trustedLoc} sourceLoc=${report.totals.sourceLoc} ratio=${report.totals.trustedRatio}`;

  if (write) {
    fs.mkdirSync(path.dirname(reportPath), { recursive: true });
    fs.writeFileSync(reportPath, serialized);
    console.log(`tcb audit: wrote ${path.relative(root, reportPath)} (${summary})`);
  } else if (check) {
    if (!fs.existsSync(reportPath)) {
      throw new Error("tcb report is missing; run node reference/scripts/tcb-audit.mjs --write");
    }
    const existing = JSON.parse(fs.readFileSync(reportPath, "utf8"));
    if (JSON.stringify(existing) !== JSON.stringify(report)) {
      throw new Error("tcb report is stale; run node reference/scripts/tcb-audit.mjs --write");
    }
    console.log(`tcb audit: report current (${summary})`);
  } else {
    process.stdout.write(serialized);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main();
  } catch (error) {
    console.error(`tcb audit failed: ${error.message}`);
    process.exit(1);
  }
}
