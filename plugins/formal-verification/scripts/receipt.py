#!/usr/bin/env python3
"""Generate or validate a PR verification receipt from proof-pack evidence."""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import read_json  # noqa: E402

ALLOWED = {"Proven", "Tested", "Trusted", "Not applicable"}
STATUS_LABEL = {"proven": "Proven", "tested": "Tested", "trusted": "Trusted", "not_applicable": "Not applicable"}


def validate(text: str) -> tuple[bool, str]:
    if not re.search(r"^##\s+Verification Receipt\s*$", text, re.M):
        return False, "missing '## Verification Receipt' header"
    if "**Commit:**" not in text:
        return False, "missing **Commit:** line"
    if "**Verified-By:**" not in text:
        return False, "missing **Verified-By:** line"
    if "Spec Mutation Score:" not in text:
        return False, "missing 'Spec Mutation Score:' line"
    if "Proof Escapes" not in text:
        return False, "missing 'Proof Escapes' line"
    if not re.search(r"New .*TRUSTED.*Assumptions:", text):
        return False, "missing 'New // TRUSTED: Assumptions' line"
    lines = text.splitlines()
    header_index = next(
        (i for i, line in enumerate(lines) if "Requirement / Behavior" in line and "Status" in line),
        -1,
    )
    if header_index < 0:
        return False, "missing verification table header"
    sep = header_index + 1
    while sep < len(lines) and not lines[sep].strip():
        sep += 1
    if not re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[sep] if sep < len(lines) else ""):
        return False, "missing markdown table separator"
    rows = 0
    for line in lines[sep + 1 :]:
        raw = line.strip()
        if not raw.startswith("|"):
            break
        cells = [c.strip() for c in raw.strip("|").split("|")]
        if len(cells) != 4:
            return False, f"table row must have 4 cells: {raw}"
        status = cells[1].replace("**", "").replace("`", "").strip()
        if status not in ALLOWED:
            return False, f"invalid status '{status}' in row: {raw}"
        rows += 1
    if rows == 0:
        return False, "verification table has no requirement rows"
    return True, f"receipt valid: {rows} requirements"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    parser.add_argument("--name")
    parser.add_argument("--commit", default="working-tree")
    parser.add_argument("--out", default=None)
    parser.add_argument("--check", default=None)
    args = parser.parse_args()

    if args.check:
        path = pathlib.Path(args.check)
        if not path.exists():
            print(f"receipt invalid: file not found: {path}", file=sys.stderr)
            return 1
        ok, message = validate(path.read_text())
        if ok:
            print(message)
            return 0
        print(f"receipt invalid: {message}", file=sys.stderr)
        return 1

    if not args.root or not args.name:
        parser.error("--root and --name are required unless --check is used")
    root = pathlib.Path(args.root).resolve()
    vdir = root / "verification" / args.name
    verdict = read_json(vdir / "VERDICT.json")
    requirements = read_json(vdir / "evidence" / "requirements.json", [])
    mutation = read_json(vdir / "evidence" / "spec_mutation.json", {})
    trust = read_json(vdir / "evidence" / "trust.json", {})
    if not isinstance(verdict, dict):
        print("receipt invalid: VERDICT.json missing; run proof_pack.py first", file=sys.stderr)
        return 1
    rows = []
    for req in requirements if isinstance(requirements, list) else []:
        status = STATUS_LABEL.get(str(req.get("status", "")).lower(), str(req.get("status", "")))
        rows.append(
            f"| {req.get('statement', '')} (`{req.get('id', '')}`) | **{status}** | {req.get('evidence', '—')} | "
            f"{'critical' if req.get('critical') else 'normal'} requirement; module `{req.get('module', 'main')}` |"
        )
    summary = mutation.get("summary", {}) if isinstance(mutation, dict) else {}
    boundaries = trust.get("trusted_boundaries", []) if isinstance(trust, dict) else []
    escapes = trust.get("escapes", []) if isinstance(trust, dict) else []
    verdicts = verdict.get("verdicts") if isinstance(verdict, dict) else None
    plan = ((verdicts or [{}])[0].get("plan") or {}) if isinstance(verdicts, list) and verdicts else {}
    text = "\n".join(
        [
            f"# PR Verification Receipt — {args.name}",
            "",
            "## Verification Receipt",
            "",
            f"**Commit:** `{args.commit}`",
            "**Verified-By:** `verification-evidence, formal-gate, proof_pack`",
            f"**Verdict:** `{verdict.get('overall', 'NOT PROVEN')}`",
            "",
            "| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |",
            "| --- | --- | --- | --- |",
            *(rows or ["| No requirements recorded | **Not applicable** | — | proof_pack found no requirements |"]),
            "",
            f"- **Spec Mutation Score:** `{summary.get('killed', 0)}/{summary.get('total', 0)} killed` "
            f"({summary.get('survived', 0)} survived, {summary.get('unviable', 0)} unviable)",
            f"- **Proof Escapes (`assume`/`admit`/`sorry`):** `{len(escapes)}`",
            f"- **New `// TRUSTED:` Assumptions:** `{len(boundaries)}`",
            f"- **Tools, to check that they are the real ones:** `{'; '.join(verdict.get('tools') or []) or 'none recorded'}`",
            "## Plan",
            "",
            f"- **Plan state:** `{plan.get('state') or 'missing'}`"
            + (f", approved by {plan.get('approver')} on {plan.get('approved_on')}" if plan.get("approver") else ""),
            f"- **Requirements traced:** `{plan.get('traced', 0)}/{plan.get('requirements', 0)}`",
            f"- **Independent review:** `{plan.get('review') or 'none'}`",
            f"- **Trusted inputs:** `{'; '.join(t['id'] + ' ' + t['state'] for t in plan.get('trust') or []) or 'none'}`",
            f"- **Assumed, not yet approved:** `{', '.join(plan.get('open_decisions') or []) or 'none'}`",
            "",
            "Generated from `VERDICT.json` and current evidence; human review belongs to the commit/PR.",
            "",
        ]
    )
    out = pathlib.Path(args.out) if args.out else vdir / "RECEIPT.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    ok, message = validate(text)
    if not ok:
        print(f"receipt invalid: {message}", file=sys.stderr)
        return 1
    print(f"wrote {out} ({message})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
