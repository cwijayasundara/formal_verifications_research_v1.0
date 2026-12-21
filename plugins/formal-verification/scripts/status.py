#!/usr/bin/env python3
"""Report where verification stands and the exact next command to run."""
from __future__ import annotations

import argparse
import pathlib
import sys
import time

STAGES = [
    ("intent", ["INTENT.md"], "formalize"),
    ("preflight", ["PREFLIGHT.md"], "formalize-preflight"),
    ("assess", ["ASSESSMENT.md"], "formalize-assess"),
    ("intent-artifact", ["INTENT_ARTIFACT.md"], "formalize-intent"),
    ("oracles", ["ORACLES.md", "evidence/oracles.json"], "formalize-oracles"),
    ("spec", ["SPEC.md", "evidence/spec_mutation.json"], "formalize-spec"),
    ("prove", ["evidence/proof.json", "evidence/model_check.json"], "formalize-prove"),
    ("verify", ["VERDICT.json", "VERIFICATION.md"], "formalize-verify"),
]


def mtime(path: pathlib.Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    vdir = root / "verification" / args.name
    print(f"# Status — {args.name}")
    print()
    print("| Stage | Artifacts present | Next command |")
    print("| --- | --- | --- |")
    current = None
    next_cmd = None
    for stage, artifacts, command in STAGES:
        present = [a for a in artifacts if (vdir / a).exists()]
        # A stage is complete when at least one expected marker exists; prove prefers proof, verify prefers verdict.
        complete = bool(present) if stage != "oracles" else (
            (vdir / "ORACLES.md").exists() or (vdir / "evidence" / "oracles.json").exists()
        )
        if stage == "prove":
            complete = (vdir / "evidence" / "proof.json").exists() or (vdir / "evidence" / "model_check.json").exists()
        print(f"| {stage} | {', '.join(present) or '—'} | {command} |")
        if complete:
            current = stage
        elif next_cmd is None:
            next_cmd = command
    if next_cmd is None and not (vdir / "VERDICT.json").exists():
        next_cmd = "formalize-verify"
    if current is None:
        current = "not started"

    stale = []
    evidence_dir = vdir / "evidence"
    proof = evidence_dir / "proof.json"
    if proof.exists():
        proof_time = mtime(proof)
        src = root / "src"
        if src.exists():
            for path in sorted(src.rglob("*")):
                if path.is_file() and mtime(path) > proof_time:
                    stale.append(path.relative_to(root).as_posix())
                    break
    print()
    print(f"**Where you are:** {current}")
    print(f"**What is stale:** {', '.join(stale) if stale else 'nothing detected'}")
    if (vdir / "VERDICT.json").exists():
        import json
        verdict = json.loads((vdir / "VERDICT.json").read_text()).get("overall", "NOT PROVEN")
        print(f"**Verdict:** {verdict}")
        if verdict != "PROVEN":
            print(f"**Next command:** `/formal-verification:formalize-verify {args.name}` (address reasons in VERIFICATION.md and re-check)")
        else:
            print(f"**Next command:** review `verification/{args.name}/REPORT.html` and open the PR")
    else:
        print(f"**Next command:** `/formal-verification:{next_cmd} {args.name}`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
