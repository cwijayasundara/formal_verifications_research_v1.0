"""Module checking: validation, SMT queries, Z3, optional certificates, caching."""

from proverlib.cache import Cache, default_cache_dir
from proverlib.certificate import CVC5_VERSION, ETHOS_VERSION, CertificateError, certify_query, load_tools
from proverlib.ir import (
    PROVER_VERSION,
    Diagnostic,
    body_hash,
    canonical_json,
    contract_hash,
    function_decl_hash,
    iter_calls,
    reachable_callees,
    sha256_hex,
    validate_module,
)
from proverlib.smt import build_query, call_obligations
from proverlib.z3_runner import run_z3

STATUS_MAP = {
    "unsat": "proved",
    "sat": "counterexample",
    "unknown": "unknown",
    "error": "error",
}


def _callee_names_in(exprs: list[dict]) -> set[str]:
    names: set[str] = set()
    for expr in exprs:
        for call in iter_calls(expr):
            names.add(call["name"])
    return names


def _deps_from_exprs(
    exprs: list[dict],
    functions_by_name: dict[str, dict],
    unfold_set: set[str],
    seen: set[str],
) -> dict:
    entries: dict[str, dict] = {}
    for cname in sorted(_callee_names_in(exprs)):
        if cname not in functions_by_name or cname in seen:
            continue
        callee = functions_by_name[cname]
        entry: dict = {"contract": contract_hash(callee)}
        spec_exprs = [*callee["requires"], *callee["ensures"]]
        spec_deps = _deps_from_exprs(spec_exprs, functions_by_name, unfold_set, seen | {cname})
        if spec_deps:
            entry["spec_deps"] = spec_deps
        if cname in unfold_set:
            entry["body"] = body_hash(callee)
            body_deps = _deps_from_exprs([callee["body"]], functions_by_name, unfold_set, seen | {cname})
            if body_deps:
                entry["body_deps"] = body_deps
        entries[cname] = entry
    return entries


def cache_key(fn: dict, functions_by_name: dict[str, dict], unfold_names) -> str:
    unfold_set = set(unfold_names)
    payload = {
        "version": PROVER_VERSION,
        "function": {
            "name": fn["name"],
            "params": fn["params"],
            "return_type": fn["return_type"],
            "requires": fn["requires"],
            "ensures": fn["ensures"],
            "body": fn["body"],
        },
        "deps": _deps_from_exprs(
            [fn["body"], *fn["requires"], *fn["ensures"]],
            functions_by_name,
            unfold_set,
            {fn["name"]},
        ),
        "unfold": sorted(unfold_set & reachable_callees(fn, functions_by_name)),
    }
    return sha256_hex(canonical_json(payload))


def check_functions(
    functions: list[dict],
    diagnostics: list[Diagnostic] | list[dict] | None = None,
    unfold: set[str] | list[str] | tuple[str, ...] = (),
    cache_dir: str | None = None,
    z3_path: str | None = None,
    timeout_s: int = 10,
    use_cache: bool = False,
    certify: bool = False,
    cert_tools_dir: str | None = None,
) -> tuple[list[dict], list[dict]]:
    """Check all functions in a module.

    Returns (results, diagnostics). Results are deterministic dicts. With
    `certify`, `proved` also needs an accepted certificate for every obligation,
    and the cache is neither read nor written.
    """
    unfold_set = set(unfold)
    diags_out: list[dict] = []
    for diag in diagnostics or []:
        diags_out.append(diag.to_dict() if isinstance(diag, Diagnostic) else dict(diag))

    module_diags = validate_module(functions)
    diags_out.extend(d.to_dict() for d in module_diags)

    invalid_names = {d.function for d in module_diags if d.function}
    invalid_names.update(d.get("function") for d in diags_out if d.get("function"))

    functions_by_name: dict[str, dict] = {}
    for fn in functions:
        functions_by_name.setdefault(fn["name"], fn)

    cache = Cache(cache_dir or default_cache_dir()) if use_cache and not certify else None
    cert_tools = None

    results: list[dict] = []
    seen: set[str] = set()
    ordered = sorted(
        functions,
        key=lambda f: (f.get("file", ""), f.get("line", 0), f.get("name", "")),
    )
    for fn in ordered:
        name = fn.get("name", "")
        if name in seen:
            continue
        seen.add(name)
        base = {
            "name": name,
            "file": fn.get("file", ""),
            "line": fn.get("line", 0),
            "status": "error",
            "hash": function_decl_hash(fn) if name in functions_by_name else "",
            "unfolded": sorted(unfold_set & reachable_callees(fn, functions_by_name)),
            "cache": "miss",
            "certificate_checked": False,
            "diagnostics": [],
            "counterexample": None,
        }
        if name in invalid_names:
            continue

        key = cache_key(fn, functions_by_name, unfold_set) if cache else None
        if cache is not None and key is not None:
            cached = cache.get(key)
            if cached is not None and cached.get("record", {}).get("status") == "proved":
                base["status"] = "proved"
                base["cache"] = "hit"
                results.append(base)
                continue

        try:
            # Call-site preconditions first, then the postcondition. The first
            # check that is not proved decides the function's status.
            violated = None
            obligations = [*call_obligations(fn, functions_by_name), None]
            for obligation in obligations:
                query = build_query(fn, functions_by_name, unfold_set, obligation)
                outcome = run_z3(
                    query.script,
                    query.params,
                    z3_path=z3_path,
                    timeout_s=timeout_s,
                )
                status = STATUS_MAP.get(outcome.status, "error")
                if status != "proved":
                    violated = obligation
                    break
                if certify:
                    cert_tools = cert_tools or load_tools(cert_tools_dir)
                    certify_query(query.script, cert_tools, timeout_s)
            base["unfolded"] = query.unfolded
            base["status"] = status
            if status == "counterexample" and violated is not None:
                base["diagnostics"] = [
                    {
                        "code": "precondition_violation",
                        "message": f"call to {violated.callee} may not satisfy its requires clause",
                        "file": fn.get("file", ""),
                        "line": fn.get("line", 0),
                        "function": name,
                    }
                ]
            if status == "counterexample":
                base["counterexample"] = outcome.values
            if status in ("error", "unknown") and outcome.message:
                base["diagnostics"] = [
                    {
                        "code": "solver_error" if status == "error" else "solver_unknown",
                        "message": outcome.message,
                        "file": fn.get("file", ""),
                        "line": fn.get("line", 0),
                        "function": name,
                    }
                ]
            if status == "proved" and certify:
                base["certificate_checked"] = True
                base["certificate"] = {
                    "solver": f"cvc5 {CVC5_VERSION}",
                    "checker": f"ethos {ETHOS_VERSION}",
                    "obligations": len(obligations),
                }
            if status == "proved" and cache is not None and key is not None:
                cache.put(key, {"status": "proved"})
        except CertificateError as exc:  # Z3 said unsat, but no certificate was accepted
            base["status"] = exc.status
            base["diagnostics"] = [
                {
                    "code": exc.code,
                    "message": str(exc),
                    "file": fn.get("file", ""),
                    "line": fn.get("line", 0),
                    "function": name,
                }
            ]
        except Exception as exc:  # solver/tool failure must never look like proved
            base["status"] = "error"
            base["diagnostics"] = [
                {
                    "code": "internal_error",
                    "message": str(exc),
                    "file": fn.get("file", ""),
                    "line": fn.get("line", 0),
                    "function": name,
                }
            ]
        results.append(base)

    return results, diags_out
