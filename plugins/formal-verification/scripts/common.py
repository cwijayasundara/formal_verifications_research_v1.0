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

    Returns (exit_code, stdout, stderr); 124 on timeout. A process whose parents have all ended in another session
    cannot be found, so it is left running, but it is not waited for.
    """
    import subprocess
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
        return proc.returncode, out, err
    except subprocess.TimeoutExpired:
        out, err = _stop(proc)
        return 124, out, err + f"\nTIMEOUT after {timeout}s"
    except BaseException:                            # interrupted: leave nothing running
        _stop(proc)
        raise


def _stop(proc) -> tuple[str, str]:
    """Kill a process that leads its own group, with everything it started, and return what it had printed."""
    import os
    import signal
    import subprocess
    groups, ours = {proc.pid}, {proc.pid}
    try:
        table = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid="], capture_output=True, text=True, timeout=5).stdout
        rows = [tuple(map(int, line.split())) for line in table.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        rows = []                                    # no ps: the group is still stopped
    while more := {pid for pid, parent, group in rows if parent in ours or group in groups} - ours:
        ours |= more                                 # a child may have started its own group or session
        groups |= {group for pid, _, group in rows if pid in ours and group in ours}
    for kill, targets in ((os.killpg, groups), (os.kill, ours)):
        for target in targets:
            try:
                kill(target, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    try:
        return proc.communicate(timeout=5)
    except subprocess.TimeoutExpired as exc:         # something still holds the pipes: take what came so far
        for pipe in (proc.stdout, proc.stderr):
            pipe.close()
        return tuple(x.decode(errors="replace") if isinstance(x, bytes) else x or "" for x in (exc.output, exc.stderr))


DEPENDENCIES = ("node_modules", ".venv", "venv", ".tools", "vendor")


def link_dependencies(root: pathlib.Path, dest: pathlib.Path) -> None:
    """Link each installed dependency folder of root into the copy at dest."""
    import os
    for folder, names, _files in os.walk(root):
        for name in list(names):
            if name in DEPENDENCIES or name in (".git", "target", "__pycache__") or (pathlib.Path(folder) / name / ".git").exists():
                names.remove(name)
                link = dest / pathlib.Path(folder).relative_to(root) / name
                if name in DEPENDENCIES and link.parent.is_dir() and not link.exists():
                    link.symlink_to(pathlib.Path(folder) / name)


class workspace_copy:
    """A temporary copy of the files git would track, with installed dependencies linked, so a check can run on a changed copy."""

    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root).resolve()

    def __enter__(self) -> pathlib.Path:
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
        link_dependencies(self.root, dest)
        return dest

    def __exit__(self, *_exc) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)
