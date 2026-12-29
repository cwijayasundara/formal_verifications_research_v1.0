#!/usr/bin/env python3
"""Check the workspace and verification toolchains before proof work."""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import md_table, write_json  # noqa: E402

TOOL_COMMANDS = [
    ("python3", ["python3", "--version"]),
    ("git", ["git", "--version"]),
    ("cargo", ["cargo", "--version"]),
    ("rustc", ["rustc", "--version"]),
    ("rustup", ["rustup", "toolchain", "list"]),
    ("verus", ["verus", "--version"]),
    ("node", ["node", "--version"]),
    ("npm", ["npm", "--version"]),
    ("java", ["java", "-version"]),
    ("kani", ["kani", "--version"]),
    ("quint", ["quint", "--version"]),
    ("lake", ["lake", "--version"]),
    ("dafny", ["dafny", "--version"]),
    ("z3", ["z3", "--version"]),
    ("cargo-mutants", ["cargo-mutants", "--version"]),
]

MANIFEST_NAMES = {
    "Cargo.toml": "cargo test",
    "package.json": "npm test",
    "pyproject.toml": "pytest / python -m unittest",
    "setup.py": "pytest / python -m unittest",
    "go.mod": "go test ./...",
    "pom.xml": "mvn test",
    "build.gradle": "gradle test",
    "build.gradle.kts": "gradle test",
    "Makefile": "make test",
}


def check_command(cmd: list[str]) -> dict:
    exe = shutil.which(cmd[0])
    if not exe and cmd[0] == "python3":
        exe = sys.executable
    if not exe:
        return {"available": False, "path": None, "version": "", "note": "not on PATH"}
    argv = [exe, *cmd[1:]]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        output = (proc.stdout or proc.stderr or "").strip().splitlines()
        first = output[0] if output else ""
        return {"available": proc.returncode == 0, "path": exe, "version": first[:160], "note": f"exit {proc.returncode}"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "path": exe, "version": "", "note": str(exc)[:160]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    tools = {}
    for name, cmd in TOOL_COMMANDS:
        tools[name] = check_command(cmd)
    # Verus can be present as `cargo verus` without a standalone `verus` on PATH.
    if not tools["verus"]["available"] and tools["cargo"]["available"]:
        cargo_verus = check_command(["cargo", "verus", "--version"])
        cargo_verus["note"] = "via cargo verus"
        if cargo_verus["available"]:
            tools["verus"] = cargo_verus
    # Local .tools directory from the ProofLab repo layout.
    for candidate in sorted(root.glob(".tools/verus-*/verus")):
        if os.access(candidate, os.X_OK) and not tools["verus"]["available"]:
            tools["verus"] = {"available": True, "path": str(candidate), "version": "local .tools", "note": "found in .tools"}
    # Python and TypeScript verifiers installed by fetch_provers.py.
    base = next((p / ".tools/polyglot" for p in (root, *root.parents) if (p / ".tools/polyglot").is_dir()), root / ".tools/polyglot")
    for name, rel in (("nagini", "nagini/bin/nagini"), ("crosshair", "crosshair/bin/crosshair"),
                      ("lemmascript", "npm/node_modules/.bin/lsc"), ("dafny", "dafny/dafny")):
        if (base / rel).exists():
            tools[name] = {"available": True, "path": str(base / rel), "version": "pinned by fetch_provers.py", "note": "local .tools/polyglot"}
        elif name not in tools:
            tools[name] = {"available": False, "path": None, "version": "", "note": "a person approves fetch_provers.py --yes"}
    jar = root / ".tools" / "tla2tools.jar"
    if jar.exists():
        tools["tla2tools"] = {"available": True, "path": str(jar), "version": "local .tools", "note": "java required for TLC"}
    else:
        tools["tla2tools"] = {"available": False, "path": None, "version": "", "note": "tla2tools.jar not found"}

    manifests = []
    commands = []
    for name, hint in MANIFEST_NAMES.items():
        path = root / name
        if path.exists():
            manifests.append(name)
            commands.append(f"{name}: {hint}")
    for path in root.glob("*.sln"):
        manifests.append(path.name)
        commands.append(f"{path.name}: dotnet test")

    writable = os.access(root, os.W_OK)
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix=".verify-preflight-", delete=True):
            pass
    except OSError:
        writable = False

    formal_ready = tools["verus"]["available"] or tools["kani"]["available"] or tools["quint"]["available"] or tools["dafny"]["available"] or tools["lake"]["available"] or (tools["java"]["available"] and tools["tla2tools"]["available"])
    data = {
        "name": args.name,
        "root": str(root),
        "writable": writable,
        "manifests": sorted(set(manifests)),
        "commands": commands,
        "tools": tools,
        "formal_toolchain_ready": bool(formal_ready),
        "notes": [
            "Missing tools are not a failure: the empirical layer can run first, and formal claims wait until a toolchain is installed.",
            "Never install tools or edit source during preflight without the person's approval.",
        ],
    }
    write_json(out / "preflight.json", data)

    rows = []
    for name in sorted(tools):
        t = tools[name]
        rows.append([name, "yes" if t["available"] else "no", t["version"] or t["note"], t["path"] or "—"])
    md = [
        f"# Preflight — {args.name}",
        "",
        f"- Root: `{root}`",
        f"- Workspace writable: **{'yes' if writable else 'no'}**",
        f"- Formal toolchain ready: **{'yes' if formal_ready else 'no'}**",
        f"- Manifests: {', '.join(sorted(set(manifests))) or 'none detected'}",
        "",
        "## Tools",
        "",
        md_table(["Tool", "Available", "Version / note", "Path"], rows),
        "",
        "## Suggested test commands",
        "",
        *( [f"- {c}" for c in commands] or ["- No standard manifest found; ask a person for the build/test commands."] ),
        "",
        "## Notes",
        "",
        "- Missing tools are not a failure: run the empirical layer first; do not make formal claims until the verifier runs.",
        "- Never install tools or edit source during preflight without human approval.",
        "",
    ]
    (out / "PREFLIGHT.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
