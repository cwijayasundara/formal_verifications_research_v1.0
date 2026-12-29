#!/usr/bin/env python3
"""Trust-gate: proof escapes, explicit // TRUSTED: boundaries, verified-source hashes."""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import sha256_file, write_json  # noqa: E402

DEFAULT_ESCAPES = [
    r"\bassume\s*\(",
    r"\badmit\s*\(",
    r"\bsorry\b",
    r"\baxiom\b",
    r"\bexternal_body\b",
    r"\bassume_specification\b",
    r"\bunsafe\b",
]
# Ways to make a Python or TypeScript verifier accept something unproved. These are matched on the raw
# text, because CrossHair and LemmaScript read their directives from comments.
LANGUAGE_ESCAPES = {
    ".py": [r"\bAssume\s*(?:\(|as\b)", r"\bContractOnly\s+as\b", r"\bDecreases\s*\(\s*None\b", r"@\s*ContractOnly\b", r"\bRequires\s*\(\s*False\s*\)", r"#\s*crosshair:\s*off\b", r"^\s*pre:\s*False\b"],
    ".ts": [r"//@\s*(?:assume|axiom|extern|skip|declare-type)\b[^\n]*", r"//@\s*requires\s+false\b"],
    ".dfy": [r"\bassume\b", r"\{:axiom\}", r"\{:extern\b", r"\{:verify\s+false\}"],
}
LANGUAGE_ESCAPES[".tsx"] = LANGUAGE_ESCAPES[".ts"]

TRUSTED_RE = re.compile(r"(?://|#)\s*TRUSTED:\s*(.*)$")
TRUSTED_TEST_RE = re.compile(r"(?://|#)\s*TRUSTED-TEST:\s*([^\s:]+)::(.+?)\s*$")
TRUSTED_EXTENSIONS = {".rs", ".py", ".ts", ".tsx", ".js", ".c", ".h", ".cs", ".lean", ".tla", ".dafny", ".fst"}


def strip_comments_and_strings(text: str) -> str:
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    text = re.sub(r"'(?:\\.|[^'\\])'", "''", text)
    return text


def scan_trusted_comments(root: pathlib.Path, roots: list[str]) -> tuple[list[dict], list[str]]:
    boundaries: list[dict] = []
    findings: list[str] = []
    for rel_root in roots:
        base = root / rel_root
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in TRUSTED_EXTENSIONS:
                continue
            rel = path.relative_to(root).as_posix()
            lines = path.read_text(errors="ignore").splitlines()
            for i, line in enumerate(lines):
                m = TRUSTED_RE.search(line)
                if not m:
                    continue
                justification = m.group(1).strip()
                entry = {
                    "file": rel,
                    "line": i + 1,
                    "justification": justification,
                    "test": None,
                    "test_exists": False,
                }
                if len(justification) < 20:
                    findings.append(f"trusted boundary missing justification in {rel}:{i + 1}")
                test_spec = None
                for j in range(i + 1, min(i + 3, len(lines))):
                    tm = TRUSTED_TEST_RE.search(lines[j])
                    if tm:
                        test_spec = (tm.group(1), tm.group(2))
                        break
                if not test_spec:
                    findings.append(f"trusted boundary missing TRUSTED-TEST in {rel}:{i + 1}")
                else:
                    entry["test"] = f"{test_spec[0]}::{test_spec[1]}"
                    test_file = root / test_spec[0]
                    if not test_file.exists():
                        findings.append(f"trusted boundary TRUSTED-TEST target file not found: {test_spec[0]}")
                    else:
                        test_text = test_file.read_text(errors="ignore")
                        if re.search(rf"\b(?:test|it)\(\s*([\"'`]){re.escape(test_spec[1])}\1", test_text) or re.search(rf"\bfn\s+{re.escape(test_spec[1])}\s*\(", test_text) or re.search(rf"\bdef\s+{re.escape(test_spec[1])}\s*\(", test_text):
                            entry["test_exists"] = True
                        else:
                            findings.append(
                                f"trusted boundary TRUSTED-TEST target not found: {test_spec[0]}::{test_spec[1]}"
                            )
                boundaries.append(entry)
    return boundaries, findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--update-hashes", action="store_true")
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    config_path = pathlib.Path(args.config).resolve() if args.config else root / "trust-config.json"
    if not config_path.exists():
        print(f"trust gate failed: config not found: {config_path}", file=sys.stderr)
        return 1
    config = json.loads(config_path.read_text())
    verified = config.get("verified_sources", [])
    if not isinstance(verified, list):
        print("trust gate failed: verified_sources must be a list", file=sys.stderr)
        return 1

    if args.update_hashes:
        for entry in verified:
            target = root / entry["path"]
            if not target.exists():
                print(f"trust gate failed: verified source missing {entry['path']}", file=sys.stderr)
                return 1
            entry["sha256"] = sha256_file(target)
        config_path.write_text(json.dumps(config, indent=2) + "\n")
        print(f"trust gate: updated hashes for {len(verified)} verified source(s)")
        return 0

    findings: list[str] = []
    escapes: list[str] = []
    verified_report = []
    for entry in verified:
        rel = entry.get("path")
        recorded = entry.get("sha256")
        if not rel or not recorded:
            findings.append("trust-config: verified source entry missing path or sha256")
            continue
        target = root / rel
        if not target.exists():
            findings.append(f"hash mismatch: verified source missing {rel}")
            verified_report.append({"path": rel, "recorded_sha256": recorded, "current_sha256": None, "match": False})
            continue
        current = sha256_file(target)
        match = current == recorded
        if not match:
            findings.append(f"hash mismatch: {rel} (recorded {recorded}, current {current})")
        verified_report.append({"path": rel, "recorded_sha256": recorded, "current_sha256": current, "match": match})

    scan_files = config.get("scan_files") or [e["path"] for e in verified if e.get("path")]
    patterns = [re.compile(p) for p in config.get("escape_patterns", DEFAULT_ESCAPES)]
    for rel in scan_files:
        target = root / rel
        if not target.exists():
            findings.append(f"scan file missing: {rel}")
            continue
        raw = target.read_text(errors="ignore")
        stripped = strip_comments_and_strings(raw)
        language = [re.compile(p, re.M) for p in LANGUAGE_ESCAPES.get(target.suffix, [])]
        for pattern in patterns + language:
            match = pattern.search(raw if pattern in language else stripped)
            if match:
                escapes.append(f"{rel}: {match.group(0).strip()}")
                findings.append(f"proof escape in {rel}: {match.group(0).strip()}")

    trusted_roots = config.get("trusted_roots", ["src"])
    boundaries, trusted_findings = scan_trusted_comments(root, trusted_roots)
    findings.extend(trusted_findings)

    ok = not findings
    data = {
        "ok": ok,
        "verified_sources": verified_report,
        "scanned_files": scan_files,
        "escapes": escapes,
        "trusted_boundaries": boundaries,
        "findings": findings,
        "summary": {
            "verified_sources": len(verified_report),
            "scan_files": len(scan_files),
            "escapes": len(escapes),
            "trusted_boundaries": len(boundaries),
            "findings": len(findings),
        },
    }
    if args.out:
        write_json(pathlib.Path(args.out), data)
    if ok:
        print(
            f"trust gate: {len(verified_report)} verified sources, "
            f"{len(boundaries)} trusted boundaries, 0 escapes"
        )
        return 0
    for finding in findings:
        print(f"trust gate failed: {finding}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
