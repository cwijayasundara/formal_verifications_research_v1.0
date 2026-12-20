#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const checklistPath = path.join(here, "..", "evaluation", "checklist.json");

function globToRegExp(glob) {
  let out = "^";
  for (let i = 0; i < glob.length; i += 1) {
    const ch = glob[i];
    if (ch === "*") {
      if (glob[i + 1] === "*") {
        if (glob[i + 2] === "/") {
          out += "(?:.*/)?";
          i += 2;
        } else {
          out += ".*";
          i += 1;
        }
      } else {
        out += "[^/]*";
      }
    } else if (ch === "?") {
      out += "[^/]";
    } else if ("\\^$.|+()[]{}".includes(ch)) {
      out += `\\${ch}`;
    } else {
      out += ch;
    }
  }
  out += "$";
  return new RegExp(out);
}

function matches(file, triggers) {
  return triggers.some((trigger) => globToRegExp(trigger).test(file));
}

const args = process.argv.slice(2);
const json = args.includes("--json");
const paths = args.filter((arg) => arg !== "--json");

const data = JSON.parse(fs.readFileSync(checklistPath, "utf8"));
const triggered = data.items
  .map((item) => ({
    id: item.id,
    trigger: item.trigger,
    check: item.check,
    origin: item.origin,
    matched: paths.filter((file) => matches(file, item.trigger)),
  }))
  .filter((item) => item.matched.length > 0)
  .sort((a, b) => a.id.localeCompare(b.id));

if (json) {
  console.log(JSON.stringify(triggered, null, 2));
} else {
  for (const item of triggered) {
    console.log(`${item.id} | ${item.trigger.join(",")} | ${item.check} | ${item.origin}`);
  }
}
