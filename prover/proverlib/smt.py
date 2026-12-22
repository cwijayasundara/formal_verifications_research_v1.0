"""SMT-LIB2 encoding for the shared IR.

Encoding is quantifier-free: callee contracts (and, when explicitly unfolded,
callee bodies) are ground-instantiated per call term. Opaque-by-default means a
caller proof uses only contract instantiations for callees not in the unfold
set.
"""

from dataclasses import dataclass

from proverlib.ir import canonical_json, iter_calls, reachable_callees

SMT_OP = {
    "+": "+",
    "-": "-",
    "*": "*",
    "//": "div",
    "%": "mod",
    "<": "<",
    "<=": "<=",
    ">": ">",
    ">=": ">=",
    "==": "=",
    "!=": "!=",
    "and": "and",
    "or": "or",
}


@dataclass
class SmtQuery:
    script: str
    params: list[str]
    unfolded: list[str]


def substitute(expr: dict, mapping: dict[str, dict]) -> dict:
    kind = expr["kind"]
    if kind == "var":
        return mapping.get(expr["name"], expr)
    if kind in ("int", "bool"):
        return expr
    if kind == "call":
        return {
            "kind": "call",
            "name": expr["name"],
            "args": [substitute(a, mapping) for a in expr["args"]],
        }
    if kind == "un":
        return {"kind": "un", "op": expr["op"], "arg": substitute(expr["arg"], mapping)}
    if kind == "bin":
        return {
            "kind": "bin",
            "op": expr["op"],
            "left": substitute(expr["left"], mapping),
            "right": substitute(expr["right"], mapping),
        }
    if kind == "ite":
        return {
            "kind": "ite",
            "cond": substitute(expr["cond"], mapping),
            "then": substitute(expr["then"], mapping),
            "else": substitute(expr["else"], mapping),
        }
    if kind == "let":
        return {
            "kind": "let",
            "name": expr["name"],
            "value": substitute(expr["value"], mapping),
            "body": substitute(expr["body"], mapping),
        }
    raise ValueError(f"unknown expression kind: {kind!r}")


def inline_lets(expr: dict) -> dict:
    kind = expr["kind"]
    if kind == "let":
        value = inline_lets(expr["value"])
        body = inline_lets(expr["body"])
        return substitute(body, {expr["name"]: value})
    if kind in ("int", "bool", "var"):
        return expr
    if kind == "call":
        return {"kind": "call", "name": expr["name"], "args": [inline_lets(a) for a in expr["args"]]}
    if kind == "un":
        return {"kind": "un", "op": expr["op"], "arg": inline_lets(expr["arg"])}
    if kind == "bin":
        return {
            "kind": "bin",
            "op": expr["op"],
            "left": inline_lets(expr["left"]),
            "right": inline_lets(expr["right"]),
        }
    if kind == "ite":
        return {
            "kind": "ite",
            "cond": inline_lets(expr["cond"]),
            "then": inline_lets(expr["then"]),
            "else": inline_lets(expr["else"]),
        }
    raise ValueError(f"unknown expression kind: {kind!r}")


def fn_symbol(name: str) -> str:
    return f"fn_{name}"


def encode_expr(expr: dict) -> str:
    kind = expr["kind"]
    if kind == "int":
        value = expr["value"]
        if value < 0:
            return f"(- {-value})"
        return str(value)
    if kind == "bool":
        return "true" if expr["value"] else "false"
    if kind == "var":
        return expr["name"]
    if kind == "call":
        args = " ".join(encode_expr(a) for a in expr["args"])
        sym = fn_symbol(expr["name"])
        return f"({sym} {args})" if args else sym
    if kind == "un":
        if expr["op"] == "-":
            inner = encode_expr(expr["arg"])
            return f"(- {inner})"
        return f"(not {encode_expr(expr['arg'])})"
    if kind == "bin":
        op = expr["op"]
        left = encode_expr(expr["left"])
        right = encode_expr(expr["right"])
        if op == "!=":
            return f"(not (= {left} {right}))"
        return f"({SMT_OP[op]} {left} {right})"
    if kind == "ite":
        return f"(ite {encode_expr(expr['cond'])} {encode_expr(expr['then'])} {encode_expr(expr['else'])})"
    if kind == "let":
        return f"(let (({expr['name']} {encode_expr(expr['value'])})) {encode_expr(expr['body'])})"
    raise ValueError(f"unknown expression kind: {kind!r}")


def conjunction(exprs: list[dict]) -> dict:
    if not exprs:
        return {"kind": "bool", "value": True}
    result = exprs[0]
    for expr in exprs[1:]:
        result = {"kind": "bin", "op": "and", "left": result, "right": expr}
    return result


def _collect_calls(expr: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for call in iter_calls(expr):
        out[canonical_json(call)] = call
    return out


def build_query(fn: dict, functions_by_name: dict, unfold_names: set[str]) -> SmtQuery:
    unfold_names = set(unfold_names)
    reachable = reachable_callees(fn, functions_by_name)
    unfolded = sorted(reachable & unfold_names)

    body_flat = inline_lets(fn["body"])
    requires = [inline_lets(r) for r in fn["requires"]]
    post_subst = [substitute(inline_lets(e), {"result": body_flat}) for e in fn["ensures"]]

    declarations: dict[str, str] = {}
    assertions: list[str] = []

    pending: dict[str, dict] = {}
    processed: set[str] = set()

    def enqueue_expr(expr: dict) -> None:
        for key, call in _collect_calls(expr).items():
            if key not in processed and key not in pending:
                pending[key] = call

    for expr in [body_flat, *requires, *post_subst]:
        enqueue_expr(expr)

    while pending:
        key = min(pending)
        call = pending.pop(key)
        processed.add(key)
        name = call["name"]
        callee = functions_by_name[name]
        sym = fn_symbol(name)
        if sym not in declarations:
            param_types = " ".join(p["type"] for p in callee["params"])
            if param_types:
                declarations[sym] = f"(declare-fun {sym} ({param_types}) {callee['return_type']})"
            else:
                declarations[sym] = f"(declare-fun {sym} () {callee['return_type']})"

        mapping = {
            param["name"]: arg
            for param, arg in zip(callee["params"], call["args"])
        }
        req_subst = [substitute(r, mapping) for r in callee["requires"]]
        ens_subst = [
            substitute(e, {**mapping, "result": call})
            for e in callee["ensures"]
        ]
        req_cond = encode_expr(conjunction(req_subst))
        ens_cond = encode_expr(conjunction(ens_subst))
        assertions.append(f"(assert (=> {req_cond} {ens_cond}))")
        for expr in [*req_subst, *ens_subst]:
            enqueue_expr(expr)

        if name in unfold_names:
            callee_body = substitute(inline_lets(callee["body"]), mapping)
            assertions.append(
                f"(assert (=> {req_cond} (= {encode_expr(call)} {encode_expr(callee_body)})))"
            )
            enqueue_expr(callee_body)

    consts = []
    for param in fn["params"]:
        consts.append((param["name"], f"(declare-const {param['name']} {param['type']})"))
    for cname, _ in consts:
        if cname in declarations:
            raise ValueError(f"parameter name collides with declaration: {cname}")

    lines = ["(set-option :produce-models true)"]
    lines.extend(declarations[k] for k in sorted(declarations))
    lines.extend(decl for _, decl in consts)
    for req in requires:
        lines.append(f"(assert {encode_expr(req)})")
    lines.extend(assertions)
    lines.append(f"(assert (not {encode_expr(conjunction(post_subst))}))")
    lines.append("(check-sat)")
    script = "\n".join(lines) + "\n"
    return SmtQuery(script=script, params=[p["name"] for p in fn["params"]], unfolded=unfolded)
