"""Independently checked certificates for `unsat` queries (opt-in `--certify`).

cvc5 finds a proof of the query and Ethos checks it. cvc5 is not trusted: a
wrong proof is rejected. Trusted here: Ethos, the CPC rule files, and this
module, above all `screen_proof` and the arguments given to Ethos.
"""

import hashlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

CVC5_VERSION = "1.5.0"
ETHOS_VERSION = "0.3.0"
# rules_digest() of proofs/eo/cpc at the cvc5-1.5.0 tag.
RULES_SHA256 = "5273e9a9b388570a1dadb57c79e8c756f24fc1b15cc79242c2ae1321f7080a02"

# The commands a refutation needs. Ethos also accepts `include`, which can load
# an unsound rule, so everything else is refused before Ethos sees the file.
PROOF_COMMANDS = {"define", "assume", "assume-push", "step", "step-pop"}
PROOF_NAME_RE = re.compile(r"@[tp][0-9]+")
PROOF_CHARS_RE = re.compile(r"[\n\t\x20-\x7e]*")
TOKEN_RE = re.compile(r"[()]|[^\s()]+")


class CertificateError(Exception):
    """No accepted certificate. `status` is the result status to report."""

    def __init__(self, code: str, status: str, message: str):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass
class CertTools:
    cvc5: str
    ethos: str
    rules: str


def _tool_error(message: str) -> CertificateError:
    return CertificateError("certificate_tool_error", "error", message)


def _missing(message: str) -> CertificateError:
    return CertificateError("certificate_missing", "unknown", message)


def _rejected(message: str) -> CertificateError:
    return CertificateError("certificate_rejected", "error", message)


def default_tools_dir() -> str:
    env = os.environ.get("PROVER_CERT_TOOLS")
    return env or str(Path(__file__).resolve().parents[2] / ".tools" / "cert")


def rules_digest(rules_dir: Path) -> str:
    """SHA-256 over the sorted relative paths and SHA-256 values of all files."""
    digest = hashlib.sha256()
    files = {p.relative_to(rules_dir).as_posix(): p for p in rules_dir.rglob("*") if p.is_file()}
    for name in sorted(files):
        digest.update(f"{name}\0{hashlib.sha256(files[name].read_bytes()).hexdigest()}\n".encode())
    return digest.hexdigest()


def _version_output(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        raise _tool_error(f"cannot run {cmd[0]}: {exc}") from exc


def load_tools(tools_dir: str | None = None) -> CertTools:
    """Locate the tools and check both versions and the rule files' content."""
    root = Path(tools_dir or default_tools_dir()).resolve()
    tools = CertTools(str(root / "cvc5"), str(root / "ethos"), str(root / "cpc"))
    for path in (tools.cvc5, tools.ethos, tools.rules):
        if not Path(path).exists():
            raise _tool_error(f"not found: {path} (run prover/scripts/fetch-cert-tools.sh)")
    if not _version_output([tools.cvc5, "--version"]).startswith(f"cvc5 {CVC5_VERSION} "):
        raise _tool_error(f"cvc5 version is not {CVC5_VERSION}: {tools.cvc5}")
    if f"This is ethos version {ETHOS_VERSION}." not in _version_output([tools.ethos, "--show-config"]).splitlines():
        raise _tool_error(f"ethos version is not {ETHOS_VERSION}: {tools.ethos}")
    if rules_digest(Path(tools.rules)) != RULES_SHA256:
        raise _tool_error(f"proof rule files do not match the pinned content: {tools.rules}")
    return tools


def screen_proof(text: str) -> str:
    """Return the proof without comment lines, or reject it.

    Only commands in PROOF_COMMANDS are allowed, and they may bind only names
    of the form @t<n> or @p<n>. Strings, quoted symbols and trailing comments
    are refused, so splitting on parentheses is exact.
    """
    lines = [line for line in text.split("\n") if not line.startswith(";")]
    body = "\n".join(lines)
    if not PROOF_CHARS_RE.fullmatch(body) or any(c in body for c in '"|;'):
        raise _rejected("proof contains characters that are not allowed")
    tokens = TOKEN_RE.findall(body)
    depth = 0
    steps = 0
    for i, token in enumerate(tokens):
        if token == ")":
            depth -= 1
            if depth < 0:
                raise _rejected("proof has unbalanced parentheses")
            continue
        if depth == 0:
            if token != "(":
                raise _rejected(f"proof has text outside a command: {token[:40]}")
            command, name = [*tokens[i + 1 : i + 3], "", ""][:2]
            if command not in PROOF_COMMANDS:
                raise _rejected(f"proof uses a command that is not allowed: {command[:40]}")
            if not PROOF_NAME_RE.fullmatch(name):
                raise _rejected(f"proof binds a name that is not allowed: {name[:40]}")
            steps += command.startswith("step")
        if token == "(":
            depth += 1
    if depth != 0:
        raise _rejected("proof has unbalanced parentheses")
    if steps == 0:
        raise _rejected("proof has no steps")
    return body


def _run_cvc5(tools: CertTools, query_path: Path, timeout_s: float) -> str:
    # Safe mode keeps cvc5 to features with full proof support. The proof
    # refers to the query's own declarations instead of repeating them.
    cmd = [tools.cvc5, "--quiet", "--safe-mode=safe", "--dump-proofs", "--proof-print-reference", str(query_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired as exc:
        raise _missing("cvc5 timeout") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise _tool_error(f"cannot run cvc5: {exc}") from exc
    lines = proc.stdout.rstrip("\n").split("\n")
    if proc.returncode != 0 or len(lines) < 4 or lines[:2] != ["unsat", "("] or lines[-1] != ")":
        detail = (proc.stderr or proc.stdout).strip().replace(str(query_path), "query.smt2")[:300]
        raise _missing(f"cvc5 gave no proof (exit {proc.returncode}): {detail}")
    return "\n".join(lines[2:-1]) + "\n"


def run_ethos(tools: CertTools, query_path: Path, proof_path: Path, timeout_s: float) -> tuple[int, str]:
    """Run Ethos; return its exit code and trimmed standard output."""
    cmd = [
        tools.ethos,
        f"--include={Path(tools.rules) / 'Cpc.eo'}",
        f"--reference={query_path}",  # every assumption must be an assertion of the query
        "--require-proof-of-false",
        str(proof_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired as exc:
        raise _tool_error("ethos timeout") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise _tool_error(f"cannot run ethos: {exc}") from exc
    output = proc.stdout.strip() or proc.stderr.strip()
    return proc.returncode, output.replace(str(proof_path), "proof.cpc").replace(str(query_path), "query.smt2")


def produce_proof(query: str, tools: CertTools, timeout_s: float) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        query_path = Path(tmp) / "query.smt2"
        query_path.write_text(query, encoding="utf-8")
        return _run_cvc5(tools, query_path, timeout_s)


def check_proof(query: str, proof: str, tools: CertTools, timeout_s: float) -> None:
    """Return only if Ethos accepts `proof` as a refutation of `query`."""
    screened = screen_proof(proof)
    with tempfile.TemporaryDirectory() as tmp:
        query_path = Path(tmp) / "query.smt2"
        query_path.write_text(query, encoding="utf-8")
        proof_path = Path(tmp) / "proof.cpc"
        proof_path.write_text(screened, encoding="utf-8")
        code, output = run_ethos(tools, query_path, proof_path, timeout_s)
    if code == 0 and output == "correct":
        return
    if code == 0 and output == "incomplete":
        raise CertificateError("certificate_incomplete", "unknown", "proof relies on an unjustified step")
    raise _rejected(f"ethos did not accept the proof (exit {code}): {output[:300]}")


def certify_query(query: str, tools: CertTools, timeout_s: float) -> str:
    """Produce and check a proof that `query` is unsatisfiable; return the proof."""
    proof = produce_proof(query, tools, timeout_s)
    check_proof(query, proof, tools, timeout_s)
    return proof
