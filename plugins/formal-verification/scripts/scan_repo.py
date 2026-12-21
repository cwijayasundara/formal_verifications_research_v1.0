#!/usr/bin/env python3
"""Scan a repository and rank high-blast-radius verification candidates."""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import md_table, write_json  # noqa: E402

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "target", "dist", "build", "out",
    ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "vendor",
    "verification", "plugins", ".superpowers", ".tools",
}
SOURCE_EXTENSIONS = {
    ".rs", ".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".java", ".kt", ".cs",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".tla", ".lean", ".dafny", ".fst",
}

SIGNALS = [
    ("crypto/consensus", 3, ["crypto", "cipher", "signature", "consensus", "ledger", "raft", "paxos", "kernel", "sandbox", "compiler"]),
    ("auth/permissions", 2, ["auth", "token", "session", "rbac", "permission", "oauth", "jwt", "login", "acl", "credential"]),
    ("billing/pricing", 2, ["billing", "payment", "price", "pricing", "invoice", "checkout", "coupon", "discount", "tax", "balance", "ledger"]),
    ("parsers/serializers", 2, ["parser", "lexer", "decode", "encode", "serialize", "deserialize", "schema", "proto", "wire", "codec"]),
    ("state machines/retries", 2, ["statemachine", "state_machine", "state", "queue", "lease", "retry", "scheduler", "lock", "idempot", "workflow"]),
]

BACKENDS = {
    ".rs": "Verus (in-place contracts) or Kani (bounded model checking); TLA+ for protocol state",
    ".ts": "LemmaScript (tech preview) or TLA+/Quint for state machines",
    ".tsx": "Property/differential tests; isolate pure decision logic for Verus/Dafny/Lean",
    ".js": "Property/differential tests; isolate pure decision logic for Verus/Dafny/Lean",
    ".jsx": "Property/differential tests; isolate pure decision logic for Verus/Dafny/Lean",
    ".py": "Property/differential tests; explicit trusted boundary or isolate pure core in Verus/Dafny/Lean",
    ".go": "Property/differential tests; explicit trusted boundary or isolate pure core in Verus/Dafny/Lean",
    ".java": "Dafny or TLA+ model with trace replay",
    ".kt": "Dafny or TLA+ model with trace replay",
    ".cs": "Pulse for C# or Dafny",
    ".c": "Pulse for C or Kani-style harness; empirical boundary tests",
    ".h": "Pulse for C or Kani-style harness; empirical boundary tests",
    ".cpp": "Property/differential tests; isolate pure core for Pulse/Dafny",
    ".hpp": "Property/differential tests; isolate pure core for Pulse/Dafny",
    ".cc": "Property/differential tests; isolate pure core for Pulse/Dafny",
    ".tla": "TLA+ (TLC/Apalache) or Quint",
    ".lean": "Lean 4 native proofs",
    ".dafny": "Dafny",
    ".fst": "F* / Pulse",
}


def walk_files(root: pathlib.Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def classify_file(rel: str, path: pathlib.Path) -> tuple[int, int, list[str]]:
    lower = rel.lower()
    try:
        content = path.read_text(errors="ignore")[:12000].lower()
    except OSError:
        content = ""
    score = 0
    reasons: list[str] = []
    tier = 0
    for label, signal_tier, keywords in SIGNALS:
        path_hits = [k for k in keywords if k in lower]
        content_hits = [k for k in keywords if k in content]
        if path_hits or content_hits:
            score += 3 * len(path_hits) + min(len(content_hits), 3)
            tier = max(tier, signal_tier)
            reasons.append(f"{label}: {', '.join(sorted(set(path_hits + content_hits))[:5])}")
    return score, tier, reasons


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    files = list(walk_files(root))
    counts: dict[str, int] = {}
    candidates = []
    manifests = []
    language_map = {
        ".rs": "Rust", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript",
        ".jsx": "JavaScript", ".py": "Python", ".go": "Go", ".java": "Java",
        ".kt": "Kotlin", ".cs": "C#", ".c": "C", ".h": "C/C++ header", ".cpp": "C++",
        ".hpp": "C++", ".cc": "C++", ".tla": "TLA+", ".lean": "Lean", ".dafny": "Dafny",
        ".fst": "F*",
    }
    for path in files:
        rel = path.relative_to(root).as_posix()
        if path.name in {"Cargo.toml", "package.json", "pyproject.toml", "setup.py", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "Makefile"} or path.name.endswith(".sln"):
            manifests.append(rel)
        ext = path.suffix.lower()
        if ext not in SOURCE_EXTENSIONS:
            continue
        lang = language_map.get(ext, ext)
        counts[lang] = counts.get(lang, 0) + 1
        try:
            lines = sum(1 for _ in path.open(errors="ignore"))
        except OSError:
            lines = 0
        score, tier, reasons = classify_file(rel, path)
        if score > 0:
            candidates.append({
                "path": rel,
                "tier": tier,
                "score": score,
                "lines": lines,
                "language": lang,
                "reasons": reasons,
                "suggested_backend": BACKENDS.get(ext, "Property + differential tests; explicit trusted boundary"),
            })
    candidates.sort(key=lambda c: (-c["tier"], -c["score"], c["path"]))
    candidates = candidates[:12]
    data = {
        "name": args.name,
        "root": str(root),
        "file_count": len(files),
        "languages": counts,
        "manifests": sorted(manifests),
        "candidates": candidates,
        "recommended": candidates[0] if candidates else None,
    }
    write_json(out / "assessment.json", data)
    rows = [
        [c["path"], f"Tier {c['tier']}", c["score"], c["lines"], "; ".join(c["reasons"]), c["suggested_backend"]]
        for c in candidates
    ]
    md = [
        f"# Assessment — {args.name}",
        "",
        f"- Root: `{root}`",
        f"- Files scanned: {len(files)}",
        f"- Languages: " + (", ".join(f"{k} ({v})" for k, v in sorted(counts.items())) or "none detected"),
        f"- Manifests: " + (", ".join(sorted(manifests)) or "none"),
        "- Tier legend: **Tier 3** critical/core infrastructure; **Tier 2** high-risk domain logic; **Tier 1** standard product; **Tier 0** low risk.",
        "",
        "## Ranked verification candidates",
        "",
        md_table(["Path", "Tier", "Score", "Lines", "Signals", "Suggested backend"], rows) if rows else "No risk signals found by path/content keyword scan; choose a module manually.",
        "",
        "## Suggested next step",
        "",
        "Start with the highest-tier candidate for the pilot. Confirm scope with a person in `formalize-intent`; never prove the whole repository at once.",
        "",
    ]
    (out / "ASSESSMENT.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
