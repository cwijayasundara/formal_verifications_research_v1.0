"""Shared helpers for the formal-verification plugin scripts."""
from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any


def write_json(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def read_json(path: pathlib.Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text())


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tail(text: str | None, limit: int = 4000) -> str:
    if not text:
        return ""
    return text[-limit:]


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    out = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |")
    return "\n".join(out)


def run_bounded(cmd: list[str], cwd=None, env: dict | None = None, timeout: float = 300.0, stdin: str | None = None):
    """subprocess.run with a limit that also stops grandchildren (sh -c, java, z3), which would keep the pipes open.

    Returns (exit_code, stdout, stderr); 124 on timeout.
    """
    import os
    import signal
    import subprocess
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
        return proc.returncode, out, err
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        return 124, out, err + f"\nTIMEOUT after {timeout}s"
    except BaseException:                            # interrupted: leave nothing running
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise


DEPENDENCIES = ("node_modules", ".venv", "venv", ".tools", "vendor")


class workspace_copy:
    """A temporary copy of the files git would track, with installed dependencies linked, so a check can run on a changed copy."""

    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root).resolve()

    def __enter__(self) -> pathlib.Path:
        import os
        import shutil
        import subprocess
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="fv-copy-")
        dest = pathlib.Path(self.tmp) / "w"
        dest.mkdir()
        listed = subprocess.run(["git", "-C", str(self.root), "ls-files", "-coz", "--exclude-standard", "--", "."],
                                capture_output=True, text=True)
        if listed.returncode == 0:
            for rel in filter(None, listed.stdout.split("\0")):
                source = self.root / rel
                if source.is_file():
                    (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, dest / rel)
        else:
            shutil.copytree(self.root, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__", *DEPENDENCIES))
        for folder, names, _files in os.walk(self.root):
            for name in list(names):
                if name in DEPENDENCIES or name in (".git", "target", "__pycache__") or (pathlib.Path(folder) / name / ".git").exists():
                    names.remove(name)
                    link = dest / pathlib.Path(folder).relative_to(self.root) / name
                    if name in DEPENDENCIES and link.parent.is_dir() and not link.exists():
                        link.symlink_to(pathlib.Path(folder) / name)
        return dest

    def __exit__(self, *_exc) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)
