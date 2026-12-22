"""Bridge to the Node/TypeScript frontend that dumps the shared IR JSON."""

import json
import subprocess
from pathlib import Path

from proverlib.ir import Diagnostic

DUMP_SCRIPT = Path(__file__).resolve().parents[1] / "ts" / "dump_ir.mjs"


def parse_file(path: str, display_path: str | None = None):
    display = display_path if display_path is not None else path
    try:
        proc = subprocess.run(
            ["node", str(DUMP_SCRIPT), str(Path(path).resolve()), display],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except Exception as exc:
        return [], [Diagnostic("frontend_error", f"TypeScript frontend failed: {exc}", display, 1)]
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or f"node exited {proc.returncode}").strip()
        return [], [Diagnostic("frontend_error", message[:500], display, 1)]
    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        return [], [Diagnostic("frontend_error", f"invalid JSON from TypeScript frontend: {exc}", display, 1)]
    functions = data.get("functions", [])
    diagnostics = []
    for raw in data.get("diagnostics", []):
        diagnostics.append(
            Diagnostic(
                raw.get("code", "frontend_error"),
                raw.get("message", ""),
                raw.get("file", display),
                raw.get("line", 1),
                raw.get("function"),
            )
        )
    return functions, diagnostics
