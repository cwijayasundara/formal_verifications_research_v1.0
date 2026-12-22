"""Invoke the pinned Z3 binary on generated SMT-LIB2 queries."""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class SolverNotFound(Exception):
    pass


@dataclass
class SolverResult:
    status: str  # "unsat" | "sat" | "unknown" | "error"
    values: dict[str, str]
    message: str = ""


def find_z3(z3_path: str | None = None) -> str:
    if z3_path:
        candidate = Path(z3_path)
    elif os.environ.get("Z3_BIN"):
        candidate = Path(os.environ["Z3_BIN"])
    else:
        repo_root = Path(__file__).resolve().parents[2]
        candidate = repo_root / ".tools" / "verus-arm64-macos" / "z3"
    if not candidate.exists() or not os.access(candidate, os.X_OK):
        raise SolverNotFound(f"Z3 binary not found or not executable: {candidate}")
    return str(candidate)


def _normalize_value(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("(-") and raw.endswith(")"):
        return "-" + raw[2:-1].strip()
    return raw


def _parse_values(output: str, params: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in re.finditer(r"\(([A-Za-z_][A-Za-z0-9_]*)\s+((?:\(-\s+\d+\))|-?\d+|true|false)\)", output):
        name, raw = match.group(1), match.group(2)
        if name in params:
            values[name] = _normalize_value(raw)
    return {p: values[p] for p in params if p in values}


def run_z3(
    script: str,
    params: list[str],
    z3_path: str | None = None,
    timeout_s: int = 10,
) -> SolverResult:
    try:
        z3 = find_z3(z3_path)
    except SolverNotFound:
        raise

    cmd = [z3, "-in", f"-T:{timeout_s}"]
    try:
        proc = subprocess.run(
            cmd,
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout_s + 5,
        )
    except subprocess.TimeoutExpired:
        return SolverResult("unknown", {}, "z3 timeout")

    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    status = None
    for line in lines:
        if line in ("sat", "unsat", "unknown"):
            status = line
            break
    if status is None:
        msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return SolverResult("error", {}, msg[:500])
    if status == "unsat":
        return SolverResult("unsat", {})
    if status == "unknown":
        msg = (proc.stderr or proc.stdout or "").strip()
        return SolverResult("unknown", {}, msg[:500])

    if not params:
        return SolverResult("sat", {})
    value_script = script + "\n(get-value (" + " ".join(params) + "))\n"
    try:
        vproc = subprocess.run(
            cmd,
            input=value_script,
            capture_output=True,
            text=True,
            timeout=timeout_s + 5,
        )
    except subprocess.TimeoutExpired:
        return SolverResult("unknown", {}, "z3 timeout during get-value")
    output = "\n".join(line for line in vproc.stdout.splitlines() if line.strip() not in ("sat", "unsat", "unknown"))
    values = _parse_values(output, params)
    if len(values) != len(params):
        return SolverResult("error", {}, f"could not parse counterexample values from: {output[:500]}")
    return SolverResult("sat", values)
