"""Shared helpers for the formal-verification plugin scripts."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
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
STANDARD = sys.stdlib_module_names - {"test"}        # Python's own modules; a folder named test is common and harmless


# Python runs the first sitecustomize.py it finds at start. This one steps aside for the next.
NEXT_START = '''
import importlib.machinery, importlib.util, os, sys
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
_next = importlib.machinery.PathFinder.find_spec("sitecustomize", sys.path)
if _next and _next.loader:
    _next.loader.exec_module(importlib.util.module_from_spec(_next))
'''
# Notes each file of the original project that Python loads while it should test the copy.
WATCH = '''
import json, os, sys
_root, _skip, _installed, _log = json.loads(%r)
_seen = set()
def _environment(real):                              # only below the project: the project itself may lie below sys.prefix
    prefixes = [os.path.realpath(p) for p in (sys.prefix, sys.base_prefix)]
    folder = os.path.dirname(real)
    while folder.startswith(_root + os.sep):
        if folder in prefixes or os.path.isfile(os.path.join(folder, "pyvenv.cfg")):
            return True
        folder = os.path.dirname(folder)
    return False
def _note(name):
    if not isinstance(name, str) or name in _seen:
        return
    _seen.add(name)
    real = os.path.realpath(name)
    if real.startswith(_root + os.sep) and not real.startswith(_skip + os.sep):
        rel = os.path.relpath(real, _root)
        if not set(rel.split(os.sep)) & set(_installed) and not _environment(real):
            with open(_log, "a") as f:
                f.write(json.dumps(rel) + chr(10))
def _audit(event, args):
    if event == "exec":
        _note(getattr(args[0], "co_filename", None))
    elif event == "import":
        _note(args[1])
open(_log, "a").close()
sys.addaudithook(_audit)
''' + NEXT_START


class CopyError(ValueError):
    """The project cannot be tested in a copy. The message says why."""


def _inside(path: pathlib.Path, root: pathlib.Path) -> pathlib.Path | None:
    """Where a path really leads in the project, from root; None for an installed dependency or anything outside."""
    real = path.resolve()
    rel = real.relative_to(root) if real.is_relative_to(root) else None
    if rel is None or set(rel.parts) & set(DEPENDENCIES) or any((root / d / "pyvenv.cfg").is_file() for d in [rel, *rel.parents][:-1]):
        return None
    return rel


def copy_env(original: pathlib.Path, copy: pathlib.Path, env: dict | None = None) -> dict:
    """The settings for a command that must test the copy.

    An editable install makes Python load the original project. The copy comes first here, and escaped() tells
    whether Python still loaded something from the original.
    """
    import os
    original, copy, env = pathlib.Path(original).resolve(), pathlib.Path(copy).resolve(), dict(os.environ if env is None else env)
    watch = copy.with_name(copy.name + "-watch")
    watch.mkdir(exist_ok=True)
    told = json.dumps([str(original), str(pathlib.Path(__file__).resolve().parent), (*DEPENDENCIES, "site-packages"), str(watch / "log")])
    (watch / "sitecustomize.py").write_text(WATCH % told)
    given = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    installed = []
    venvs = [cfg.parent for where in ("*", ".tox/*", ".nox/*") for cfg in sorted(original.glob(f"{where}/pyvenv.cfg"))]
    for venv in filter(None, (*venvs, env.get("VIRTUAL_ENV"))):
        for pth in sorted(p for where in ("lib/python*", "Lib") for p in pathlib.Path(venv).glob(f"{where}/site-packages/*.pth")):
            installed += [str(pth.parent / line) for line in pth.read_text(errors="replace").splitlines() if line.strip() and not line.startswith(("import ", "import\t", "#"))]
    paths = [str(watch), str(copy), *([str(copy / "src")] if (copy / "src").is_dir() else [])]
    for p, keep in [*((p, False) for p in installed), *((p, True) for p in given)]:
        rel = _inside(pathlib.Path(p), original) if os.path.isabs(p) else None
        if rel is not None and (copy / rel).exists():
            paths.append(str(copy / rel))
        elif keep:
            paths.append(p)
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
    env["FV_COPY"] = str(copy)
    env["UV_NO_SYNC"] = "1"                          # uv run would point the linked .venv at the copy
    return env


def standard_name(folder: pathlib.Path, names=STANDARD) -> pathlib.Path | None:
    """The first file or package in a folder that has the name of one of Python's own modules."""
    return next((p for p in sorted(folder.iterdir()) if p.name.split(".")[0] in names
                 and (p.suffix in (".py", ".pyc", ".so") or (p / "__init__.py").is_file())), None) if folder.is_dir() else None


def hidden_module(env: dict, names=STANDARD) -> str:
    """Why a command may fail in the copy but not in the project: copy_env puts the copy's folders before Python's own modules."""
    import os
    copy = pathlib.Path(env["FV_COPY"])
    for folder in map(pathlib.Path, env.get("PYTHONPATH", "").split(os.pathsep)):
        hit = standard_name(folder, names) if folder.is_relative_to(copy) else None
        if hit:
            return f"{hit.relative_to(copy)} has the name of a standard Python module and hides it. Only the run on a copy is affected, " \
                   "because its folders come first there. Rename the file, or move it into a package folder"
    return ""


def escaped(copy: pathlib.Path, python: bool = False) -> str:
    """Why the runs in this copy say nothing about it. Empty when Python loaded nothing from the original project.

    python: the command is known to start Python, so it must have used copy_env.
    """
    copy = pathlib.Path(copy).resolve()
    log = copy.with_name(copy.name + "-watch") / "log"
    if not log.is_file():
        return "Python ignored PYTHONPATH, so it may have tested the original project; run it without -E or -I" if python else ""
    lines = log.read_text().splitlines()
    return f"{json.loads(lines[0])} was loaded from the original project, not from the changed copy; reinstall the project without -e, " \
           "or remove the fixed path to it" if lines else ""


def link_dependencies(root: pathlib.Path, dest: pathlib.Path) -> None:
    """Link each installed dependency folder of root into the copy at dest."""
    import os
    root = pathlib.Path(root).resolve()
    for folder, names, _files in os.walk(root):
        for name in list(names):
            if name in DEPENDENCIES or name in (".git", "target", "__pycache__") or (pathlib.Path(folder) / name / ".git").exists():
                names.remove(name)
                link = dest / pathlib.Path(folder).relative_to(root) / name
                if name in DEPENDENCIES and link.parent.is_dir() and not link.exists():
                    _link(pathlib.Path(folder) / name, link, root, dest)


def _link(source: pathlib.Path, link: pathlib.Path, root: pathlib.Path, dest: pathlib.Path) -> None:
    """Link one dependency folder. In node_modules, a link to a package of the project itself must lead to the copy."""
    entries = [e for p in source.iterdir() for e in (p.iterdir() if p.is_dir() and not p.is_symlink() and (p.name[0] == "@" or p.name == ".bin") else [p])] \
        if source.name == "node_modules" else []
    own = {e: rel for e in entries if e.is_symlink() and e.exists() for rel in [_inside(e, root)] if rel is not None}
    if not own:
        link.symlink_to(source)
        return
    for e in entries:
        place = link / e.relative_to(source)
        place.parent.mkdir(parents=True, exist_ok=True)
        if e in own and not (dest / own[e]).exists():
            raise CopyError(f"{e.relative_to(root)} leads to {own[e]}, which is not in the copy, so the original would be tested; "
                            "track that folder in git, or install the package without a link")
        place.symlink_to(dest / own[e] if e in own else e)


class workspace_copy:
    """A temporary copy of the files git would track, with installed dependencies linked, so a check can run on a changed copy.

    Run commands in it with env=copy_env(root, copy), then read escaped(copy). Raises CopyError.
    """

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
        try:
            link_dependencies(self.root, dest)
        except CopyError:
            self.__exit__()
            raise
        return dest

    def __exit__(self, *_exc) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)
