#!/usr/bin/env python3
"""Test a project's verify skill, so agents can rely on it.

  verify_skill.py --root . [--skill .claude/skills/verify/SKILL.md] [--runs 3] [--max-seconds 120]

It checks that the skill is complete and names real files, then runs its fast check several times on a copy of
the project: it must pass every time, in time, without changing tracked files. Last, it makes small code
changes in the Python and TypeScript files of the feature map, one at a time; the check should fail on them.
Read the skill's commands first: this runs them.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time

import test_gap
from common import CopyError, copy_env, escaped, hidden_module, run_bounded, sha256_file, tail, workspace_copy

SECTIONS = ("Feature map", "Fast check", "Full checks", "When a check fails", "Flaky tests")


def parse(text: str) -> tuple[dict, dict]:
    head = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = dict(re.findall(r"^(\w[\w-]*):[ \t]*(.+)$", head.group(1), re.M)) if head else {}
    parts = re.split(r"^## +(.+?)\s*$", text, flags=re.M)
    return meta, {parts[i].strip().lower(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def inspect(root: pathlib.Path, text: str) -> tuple[list[str], str, list[str]]:
    """(problems, fast command, feature files)"""
    meta, sections = parse(text)
    problems = [f"frontmatter has no {k}" for k in ("name", "description") if not meta.get(k)]
    problems += [f"section '{s}' is missing or empty" for s in SECTIONS if not sections.get(s.lower(), "").strip()]
    fence = re.search(r"```(?:bash|sh)\n(.*?)```", sections.get("fast check", ""), re.S)
    command = fence.group(1).strip() if fence else ""
    if not command:
        problems.append("'Fast check' needs one bash block")
    named = sorted(set(re.findall(r"`([\w./-]+\.\w+)`", sections.get("feature map", ""))))
    if not named:
        problems.append("'Feature map' names no files")
    problems += [f"feature map names {f}, which does not exist" for f in named if not (root / f).is_file()]
    if "<" in command or "TODO" in text:
        problems.append("placeholders are still in the skill")
    return problems, command, [f for f in named if (root / f).is_file()]


def trial(root: pathlib.Path, command: str, files: list[str], runs: int, limit: float, changes: int) -> dict:
    report: dict = {"runs": [], "problems": [], "changes": [], "not_stressed": [f for f in files if not f.endswith((".py", ".ts"))]}
    with workspace_copy(root) as work:
        before = {p: sha256_file(p) for p in work.rglob("*") if p.is_file() and not p.is_symlink()}
        for i in range(runs):
            started = time.monotonic()
            code, out, err = run_bounded(["bash", "-c", command], cwd=work, env=copy_env(root, work), timeout=limit)
            took = round(time.monotonic() - started, 1)
            report["runs"].append({"exit_code": code, "seconds": took})
            if code != 0:
                why = f"took longer than {limit:.0f} s" if code == 124 else f"exited {code}"
                report["problems"].append(f"run {i + 1} {why}: {tail(out + err, 600)}\n{hidden_module(copy_env(root, work))}".rstrip())
                break
        edited = sorted(p.relative_to(work).as_posix() for p, h in before.items() if not p.exists() or sha256_file(p) != h)
        if escaped(work):
            report["problems"].append(escaped(work))
        if edited:
            report["problems"].append("the check changes tracked files: " + ", ".join(edited[:5]))
    if report["problems"]:
        return report
    for rel in files:
        if rel in report["not_stressed"]:
            continue
        text = (root / rel).read_text()
        every = set(range(1, text.count("\n") + 2))
        tried = [test_gap.try_change(root, rel, c, [command], limit) for c in test_gap.changes(text, rel, every, changes)]
        report["changes"] += tried
        real = [t for t in tried if t["status"] != "unviable"]
        if real and all(t["status"] == "survived" for t in real):
            report["problems"].append(f"the check noticed none of {len(real)} changes to {rel}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".")
    parser.add_argument("--skill", default=".claude/skills/verify/SKILL.md")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--max-seconds", type=float, default=120.0)
    parser.add_argument("--changes", type=int, default=4, help="small changes to try per file")
    parser.add_argument("--no-run", action="store_true", help="only read the skill")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    path = root / args.skill
    if not path.is_file():
        print(f"no skill at {args.skill}", file=sys.stderr)
        return 2
    problems, command, files = inspect(root, path.read_text())
    report = {"skill": args.skill, "command": command, "runs": [], "changes": [], "not_stressed": [], "problems": problems}
    if not problems and not args.no_run:
        try:
            report.update(trial(root, command, files, args.runs, args.max_seconds, args.changes))
        except CopyError as exc:
            report["problems"].append(str(exc))
    report["ok"] = not report["problems"]
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if report["runs"]:
            print(f"fast check: {sum(r['exit_code'] == 0 for r in report['runs'])} of {len(report['runs'])} runs passed, "
                  f"slowest {max(r['seconds'] for r in report['runs'])} s")
        for t in report["changes"]:
            print(f"  {t['status']}: {t['file']}: {t['change']}")
        for f in report["not_stressed"]:
            print(f"  not tried with changed code (only Python and TypeScript are): {f}")
        print("\n".join("problem: " + p for p in report["problems"]) or "ok")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
