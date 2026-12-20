#!/usr/bin/env python3
"""Spec-clause mutation harness for ProofLab (Verus contracts + TLA+ model)."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent
ROOT = REFERENCE.parent
TOOLS = ROOT / ".tools"
SCRATCH = REFERENCE / "evaluation" / "scratch" / "mutate-spec"
SHARED_TARGET = REFERENCE / "target" / "mutants"

VERUS_MUTANTS = [
    {
        "id": "V1-cutoff-ge-to-gt",
        "file": "src/pricing.rs",
        "find": "result == if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS {",
        "replace": "result == if total_after_discount_cents > FREE_SHIPPING_THRESHOLD_CENTS {",
        "description": "shipping cutoff strict > instead of inclusive >=",
    },
    {
        "id": "V2-factor-100-to-101",
        "file": "src/pricing.rs",
        "find": "result == (subtotal_cents * (100 - percent)) / 100,",
        "replace": "result == (subtotal_cents * (101 - percent)) / 100,",
        "description": "coupon factor 101 - percent instead of 100 - percent",
    },
    {
        "id": "V3-ensures-weakened-le",
        "file": "src/pricing.rs",
        "find": "result == (subtotal_cents * (100 - percent)) / 100,",
        "replace": "result <= (subtotal_cents * (100 - percent)) / 100,",
        "description": "weaken coupon postcondition to a one-sided upper bound",
    },
    {
        "id": "V4-remove-apply-coupon-requires",
        "file": "src/pricing.rs",
        "find": (
            "    requires\n"
            "        subtotal_cents <= MAX_SUBTOTAL_CENTS,\n"
            "        percent <= 100,\n"
            "    ensures\n"
            "        result == (subtotal_cents * (100 - percent)) / 100,"
        ),
        "replace": (
            "    ensures\n"
            "        result == (subtotal_cents * (100 - percent)) / 100,"
        ),
        "description": "drop apply_coupon input preconditions",
    },
    {
        "id": "V5-shipping-ensures-always-zero",
        "file": "src/pricing.rs",
        "find": (
            "        result == if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS {\n"
            "            0\n"
            "        } else {\n"
            "            SHIPPING_FEE_CENTS\n"
            "        },"
        ),
        "replace": "        result == 0,",
        "description": "shipping postcondition claims fee is always zero",
    },
    {
        "id": "V6-order-total-fee-branches-swapped",
        "file": "src/pricing.rs",
        "find": (
            "        {\n"
            "            0u64\n"
            "        } else {\n"
            "            SHIPPING_FEE_CENTS\n"
            "        },"
        ),
        "replace": (
            "        {\n"
            "            SHIPPING_FEE_CENTS\n"
            "        } else {\n"
            "            0u64\n"
            "        },"
        ),
        "description": "order_total shipping fee branches swapped",
    },
]

TLA_MUTANTS = [
    {
        "id": "T1-refresh-resurrects-revoked",
        "file": "AuthToken.tla",
        "find": (
            "Refresh ==\n"
            '    /\\ state = "active"\n'
            "    /\\ now < expiry\n"
            "    /\\ \\E ttl \\in 1..2 :\n"
            "        /\\ now + ttl <= 4\n"
            "        /\\ expiry' = now + ttl\n"
            "    /\\ UNCHANGED <<state, now, role, terminal_seen>>"
        ),
        "replace": (
            "Refresh ==\n"
            '    /\\ state \\in {"active", "revoked"}\n'
            "    /\\ now < expiry\n"
            "    /\\ \\E ttl \\in 1..2 :\n"
            "        /\\ now + ttl <= 4\n"
            "        /\\ expiry' = now + ttl\n"
            '    /\\ state\' = "active"\n'
            "    /\\ UNCHANGED <<now, role, terminal_seen>>"
        ),
        "description": "allow Refresh from a revoked token (resurrection)",
    },
    {
        "id": "T2-expire-sets-active",
        "file": "AuthToken.tla",
        "find": 'Expire ==\n    /\\ state \\in {"issued", "active"}\n    /\\ now >= expiry\n    /\\ state\' = "expired"',
        "replace": 'Expire ==\n    /\\ state \\in {"issued", "active"}\n    /\\ now >= expiry\n    /\\ state\' = "active"',
        "description": "Expire leaves the token active while marking terminal_seen",
    },
    {
        "id": "T3-refresh-changes-role",
        "file": "AuthToken.tla",
        "find": "    /\\ UNCHANGED <<state, now, role, terminal_seen>>",
        "replace": '    /\\ role\' = "admin"\n    /\\ UNCHANGED <<state, now, terminal_seen>>',
        "description": "Refresh escalates role to admin",
    },
]


def apply_mutation(text: str, find: str, replace: str) -> str:
    count = text.count(find)
    if count != 1:
        raise ValueError(f"mutation pattern matched {count} times (expected 1): {find!r}")
    return text.replace(find, replace, 1)


def classify_verus_output(output: str) -> tuple[str, str]:
    if re.search(r"-->\s+\S*pricing_spots\.rs", output):
        if re.search(r"-->\s+\S*src/pricing\.rs", output):
            return ("killed", "proof")
        return ("killed", "spot")
    if re.search(r"-->\s+\S*src/pricing\.rs", output):
        return ("killed", "proof")
    if re.search(r"verification results::\s+\d+ verified,\s+0 errors", output):
        return ("survived", "none")
    if re.search(r"\berror\b", output):
        return ("killed", "proof")
    return ("survived", "none")


def copy_crate(dest: pathlib.Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    def ignore(_dir: str, names: list[str]) -> set[str]:
        return {
            n
            for n in names
            if n in {"target", ".git", ".superpowers", "__pycache__"}
        }

    for entry in REFERENCE.iterdir():
        if entry.name in {"target", "evaluation"}:
            continue
        target = dest / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, ignore=ignore, copy_function=shutil.copyfile)
        else:
            shutil.copyfile(entry, target)
    (dest / "evaluation").mkdir(exist_ok=True)


def verus_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in ("verus-x86-linux", "verus-arm64-macos"):
        candidate = TOOLS / name
        if (candidate / "verus").exists():
            env["PATH"] = f"{candidate}{os.pathsep}" + env.get("PATH", "")
            break
    else:
        env["PATH"] = f"{TOOLS / 'verus-arm64-macos'}{os.pathsep}" + env.get("PATH", "")
    env["CARGO_TARGET_DIR"] = str(SHARED_TARGET)
    return env


def run_verus_mutant(mutant: dict) -> tuple[str, str]:
    scratch = SCRATCH / mutant["id"]
    copy_crate(scratch)
    target_file = scratch / mutant["file"]
    try:
        original = target_file.read_text()
        mutated = apply_mutation(original, mutant["find"], mutant["replace"])
    except (OSError, ValueError) as exc:
        print(f"{mutant['id']} | verus | unviable | none | {exc}", flush=True)
        return ("unviable", "none")
    target_file.write_text(mutated)
    try:
        proc = subprocess.run(
            ["cargo", "verus", "verify"],
            cwd=scratch,
            env=verus_env(),
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        print(f"{mutant['id']} | verus | unviable | none | timeout", flush=True)
        return ("unviable", "none")

    if proc.returncode == 0:
        status, killer = ("survived", "none")
    else:
        status, killer = classify_verus_output(output)
    print(f"{mutant['id']} | verus | {status} | {killer} | {mutant['description']}", flush=True)
    return (status, killer)


def find_java() -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = pathlib.Path(java_home) / "bin" / "java"
        if candidate.exists():
            return str(candidate)
    for candidate in (
        "/opt/homebrew/opt/openjdk@21/bin/java",
        "/opt/homebrew/opt/openjdk/bin/java",
    ):
        if pathlib.Path(candidate).exists():
            return candidate
    raise RuntimeError("Java not found (set JAVA_HOME or install openjdk@21)")


def run_tla_mutant(mutant: dict) -> tuple[str, str]:
    scratch = SCRATCH / mutant["id"]
    if scratch.exists():
        shutil.rmtree(scratch)
    tla_dir = scratch / "verification" / "tla"
    shutil.copytree(REFERENCE / "verification" / "tla", tla_dir, copy_function=shutil.copyfile)
    spec_path = tla_dir / mutant["file"]
    try:
        original = spec_path.read_text()
        mutated = apply_mutation(original, mutant["find"], mutant["replace"])
    except (OSError, ValueError) as exc:
        print(f"{mutant['id']} | tla | unviable | none | {exc}", flush=True)
        return ("unviable", "none")
    spec_path.write_text(mutated)
    java = find_java()
    jar = TOOLS / "tla2tools.jar"
    try:
        proc = subprocess.run(
            [java, "-jar", str(jar), "-config", "AuthToken.cfg", "AuthToken.tla"],
            cwd=tla_dir,
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        print(f"{mutant['id']} | tla | unviable | none | timeout", flush=True)
        return ("unviable", "none")

    if proc.returncode != 0 or re.search(
        r"Invariant .* is violated|Error:.*violat|Error:.*counterexample", output, re.I
    ):
        status, killer = ("killed", "tlc")
    else:
        status, killer = ("survived", "none")
    print(f"{mutant['id']} | tla | {status} | {killer} | {mutant['description']}", flush=True)
    return (status, killer)


def selftest() -> bool:
    checks = []
    checks.append(apply_mutation("a >= b", ">=", ">") == "a > b")
    for bad in (("abc", "x", "y"), ("x x", "x", "y")):
        try:
            apply_mutation(*bad)
            checks.append(False)
        except ValueError:
            checks.append(True)
    checks.append(
        classify_verus_output("error: postcondition not satisfied\n --> src/pricing.rs:1:1\n")
        == ("killed", "proof")
    )
    checks.append(
        classify_verus_output(
            "error: assertion failed\n --> src/../verification/spots/pricing_spots.rs:1:1\n"
        )
        == ("killed", "spot")
    )
    checks.append(
        classify_verus_output("verification results:: 14 verified, 0 errors\n")
        == ("survived", "none")
    )
    passed = sum(1 for c in checks if c)
    print(f"mutate-spec selftest: {passed}/{len(checks)} passed")
    return all(checks)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["verus", "tla", "all"], default="all")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return 0 if selftest() else 1

    results = []
    if args.backend in ("verus", "all"):
        for mutant in VERUS_MUTANTS:
            status, killer = run_verus_mutant(mutant)
            results.append(
                {
                    "id": mutant["id"],
                    "backend": "verus",
                    "status": status,
                    "killer": killer,
                    "description": mutant["description"],
                }
            )
    if args.backend in ("tla", "all"):
        for mutant in TLA_MUTANTS:
            status, killer = run_tla_mutant(mutant)
            results.append(
                {
                    "id": mutant["id"],
                    "backend": "tla",
                    "status": status,
                    "killer": killer,
                    "description": mutant["description"],
                }
            )

    killed = sum(1 for r in results if r["status"] == "killed")
    survived = [r for r in results if r["status"] == "survived"]
    unviable = sum(1 for r in results if r["status"] == "unviable")
    print(
        f"spec mutation: {killed}/{len(results)} killed, {len(survived)} survived, {unviable} unviable"
    )
    if args.json:
        print(json.dumps(results, indent=2))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
