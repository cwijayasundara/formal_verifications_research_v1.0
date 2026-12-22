"""Module checking: validation, SMT query generation, Z3 invocation."""

from proverlib.ir import Diagnostic, function_decl_hash, validate_module
from proverlib.smt import build_query
from proverlib.z3_runner import run_z3

STATUS_MAP = {
    "unsat": "proved",
    "sat": "counterexample",
    "unknown": "unknown",
    "error": "error",
}


def check_functions(
    functions: list[dict],
    diagnostics: list[Diagnostic] | list[dict] | None = None,
    unfold: set[str] | list[str] | tuple[str, ...] = (),
    cache_dir: str | None = None,
    z3_path: str | None = None,
    timeout_s: int = 10,
    use_cache: bool = False,
) -> tuple[list[dict], list[dict]]:
    """Check all functions in a module.

    Returns (results, diagnostics). `results` are deterministic dicts per plan
    schema; `use_cache`/`cache_dir` are extended in the caching task.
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
            "hash": function_decl_hash(fn) if name in functions_by_name else "",
            "unfolded": [],
            "cache": "miss",
            "diagnostics": [],
            "counterexample": None,
        }
        if name in invalid_names:
            continue
        try:
            query = build_query(fn, functions_by_name, unfold_set)
            base["unfolded"] = query.unfolded
            outcome = run_z3(
                query.script,
                query.params,
                z3_path=z3_path,
                timeout_s=timeout_s,
            )
            status = STATUS_MAP.get(outcome.status, "error")
            base["status"] = status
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
