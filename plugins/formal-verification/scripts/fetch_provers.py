#!/usr/bin/env python3
"""Install pinned Python and TypeScript verifiers into <root>/.tools/polyglot (never system-wide).

Without --yes it only prints what it would download. Dafny archives are checked against --dafny-sha256
or the pinned digest below; PyPI and npm packages are pinned by version.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile

PINS = {
    "nagini": "nagini==1.3.1",
    "crosshair": "crosshair-tool==0.0.119",
    "dafny": "4.11.0",
    "lemmascript": "lemmascript@0.6.26",
}
DAFNY = {
    ("Darwin", "arm64"): "arm64-macos-13",
    ("Darwin", "x86_64"): "x64-macos-13",
    ("Linux", "x86_64"): "x64-ubuntu-22.04",
}
DAFNY_SHA256 = {
    "arm64-macos-13": "c90c75e7d5db9c6ccbb7127840dfe43f0ac938b039a7ebed146d8ead383a572f",
    "x64-macos-13": "5fc0de946c5b2fad33f16bd22a5b06f4fd0dfa7f6d770284237e3f1f3ca9f73d",
    "x64-ubuntu-22.04": "a46a9ff7cdd720f7955854c78e95df13f4cfe6b80691b05f8654fe19e8267179",
}
GROUPS = {"python": ("nagini", "crosshair"), "typescript": ("dafny", "lemmascript")}


def sh(*cmd: str, cwd: pathlib.Path | None = None) -> None:
    print("+ " + " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def venv(path: pathlib.Path, packages: list[str]) -> None:
    """A venv on Python 3.12-3.14: Nagini supports no other version."""
    if shutil.which("uv"):
        if not (path / "bin/python").exists():
            sh("uv", "venv", "--python", "3.12", str(path))
        sh("uv", "pip", "install", "--python", str(path / "bin/python"), *packages)
        return
    exe = next((e for e in ("python3.12", "python3.13", "python3.14") if shutil.which(e)), None)
    if not exe:
        raise SystemExit("need uv, or Python 3.12-3.14, for the Python verifiers")
    if not (path / "bin/python").exists():
        sh(exe, "-m", "venv", str(path))
    sh(str(path / "bin/python"), "-m", "pip", "install", "-q", *packages)


def fetch_dafny(dest: pathlib.Path) -> None:
    if (dest / "dafny/dafny").exists():
        return
    tag = DAFNY.get((platform.system(), platform.machine()))
    if not tag:
        raise SystemExit(f"no pinned Dafny build for {platform.system()} {platform.machine()}")
    name = f"dafny-{PINS['dafny']}-{tag}.zip"
    url = f"https://github.com/dafny-lang/dafny/releases/download/v{PINS['dafny']}/{name}"
    archive = dest / name
    print(f"+ download {url}")
    with urllib.request.urlopen(url, timeout=300) as src, archive.open("wb") as out:
        shutil.copyfileobj(src, out)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != DAFNY_SHA256.get(tag):
        archive.unlink()
        raise SystemExit(f"{name}: SHA-256 {digest} does not match the pin; nothing was unpacked")
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(dest)
    archive.unlink()
    for exe in ("dafny", "Dafny", "z3/bin/z3-4.12.1", "z3/bin/z3-4.8.5"):
        if (dest / "dafny" / exe).exists():
            (dest / "dafny" / exe).chmod(0o755)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", required=True)
    parser.add_argument("--language", choices=("python", "typescript", "all"), default="all")
    parser.add_argument("--yes", action="store_true", help="a person approved these downloads")
    args = parser.parse_args()
    dest = pathlib.Path(args.root).resolve() / ".tools/polyglot"
    wanted = [t for lang, tools in GROUPS.items() if args.language in (lang, "all") for t in tools]
    print(json.dumps({"dest": str(dest), "pins": {t: PINS[t] for t in wanted}}, indent=2))
    if not args.yes:
        print("dry run: re-run with --yes after a person approves the downloads")
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    if "nagini" in wanted:
        venv(dest / "nagini", [PINS["nagini"], "setuptools<81"])      # pins its own z3-solver
        venv(dest / "crosshair", [PINS["crosshair"]])
    if "dafny" in wanted:
        fetch_dafny(dest)
        npm = dest / "npm"
        npm.mkdir(exist_ok=True)
        if not (npm / "package.json").exists():
            (npm / "package.json").write_text('{"private": true}\n')
        sh("npm", "install", "--no-audit", "--no-fund", "--save-exact", PINS["lemmascript"], cwd=npm)
    print(f"installed into {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())