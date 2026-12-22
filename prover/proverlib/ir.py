"""Shared IR for the polyglot contract prover: expression nodes, validation, hashing."""

import hashlib
import json
import re
from dataclasses import dataclass

IR_SCHEMA = "prooflab.prover.ir.v1"
REPORT_SCHEMA = "prooflab.prover.report.v1"
PROVER_VERSION = "0.1.0"

VALID_TYPES = {"Int", "Bool"}
VALID_BIN_OPS = {"+", "-", "*", "//", "%", "<", "<=", ">", ">=", "==", "!=", "and", "or"}
VALID_UN_OPS = {"-", "not"}
DIV_OPS = {"//", "%"}
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class Diagnostic:
    code: str
    message: str
    file: str
    line: int
    function: str | None = None

    def to_dict(self) -> dict:
        out = {
            "code": self.code,
            "message": self.message,
            "file": self.file,
            "line": self.line,
        }
        if self.function is not None:
            out["function"] = self.function
        return out


def int_e(value: int) -> dict:
    return {"kind": "int", "value": value}


def bool_e(value: bool) -> dict:
    return {"kind": "bool", "value": bool(value)}


def var_e(name: str) -> dict:
    return {"kind": "var", "name": name}


def call_e(name: str, args: list[dict]) -> dict:
    return {"kind": "call", "name": name, "args": list(args)}


def un_e(op: str, arg: dict) -> dict:
    return {"kind": "un", "op": op, "arg": arg}


def bin_e(op: str, left: dict, right: dict) -> dict:
    return {"kind": "bin", "op": op, "left": left, "right": right}


def ite_e(cond: dict, then: dict, els: dict) -> dict:
    return {"kind": "ite", "cond": cond, "then": then, "else": els}


def let_e(name: str, value: dict, body: dict) -> dict:
    return {"kind": "let", "name": name, "value": value, "body": body}


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def function_decl_hash(fn: dict) -> str:
    payload = {
        "name": fn["name"],
        "params": fn["params"],
        "return_type": fn["return_type"],
        "requires": fn["requires"],
        "ensures": fn["ensures"],
        "body": fn["body"],
    }
    return sha256_hex(canonical_json(payload))


def contract_hash(fn: dict) -> str:
    payload = {
        "name": fn["name"],
        "params": fn["params"],
        "return_type": fn["return_type"],
        "requires": fn["requires"],
        "ensures": fn["ensures"],
    }
    return sha256_hex(canonical_json(payload))


def body_hash(fn: dict) -> str:
    payload = {"name": fn["name"], "params": fn["params"], "body": fn["body"]}
    return sha256_hex(canonical_json(payload))


def iter_calls(expr: dict):
    """Yield call nodes in deterministic pre-order."""
    kind = expr.get("kind")
    if kind == "call":
        yield expr
        for arg in expr["args"]:
            yield from iter_calls(arg)
    elif kind == "un":
        yield from iter_calls(expr["arg"])
    elif kind == "bin":
        yield from iter_calls(expr["left"])
        yield from iter_calls(expr["right"])
    elif kind == "ite":
        yield from iter_calls(expr["cond"])
        yield from iter_calls(expr["then"])
        yield from iter_calls(expr["else"])
    elif kind == "let":
        yield from iter_calls(expr["value"])
        yield from iter_calls(expr["body"])


def _call_name(node: dict) -> str:
    return node["name"]


def collect_callee_names(fn: dict) -> set[str]:
    names: set[str] = set()
    for expr in [fn.get("body"), *fn.get("requires", []), *fn.get("ensures", [])]:
        if expr is None:
            continue
        for call in iter_calls(expr):
            names.add(_call_name(call))
    return names


def reachable_callees(fn: dict, functions_by_name: dict) -> set[str]:
    seen: set[str] = set()
    stack = list(collect_callee_names(fn))
    while stack:
        name = stack.pop()
        if name in seen or name not in functions_by_name:
            continue
        seen.add(name)
        stack.extend(collect_callee_names(functions_by_name[name]))
    return seen


def _validate_expr(
    expr: dict,
    allowed_vars: set[str],
    functions_by_name: dict,
    file: str,
    line: int,
    function: str,
    diags: list[Diagnostic],
) -> None:
    if not isinstance(expr, dict) or "kind" not in expr:
        diags.append(Diagnostic("invalid_ir", "expression node must be a dict with kind", file, line, function))
        return
    kind = expr["kind"]
    if kind == "int":
        value = expr.get("value")
        if not isinstance(value, int) or isinstance(value, bool):
            diags.append(Diagnostic("invalid_ir", "int node requires an integer value", file, line, function))
        return
    if kind == "bool":
        if not isinstance(expr.get("value"), bool):
            diags.append(Diagnostic("invalid_ir", "bool node requires a boolean value", file, line, function))
        return
    if kind == "var":
        name = expr.get("name", "")
        if not isinstance(name, str) or not IDENT_RE.match(name):
            diags.append(Diagnostic("invalid_ir", f"invalid variable name: {name!r}", file, line, function))
        elif name not in allowed_vars:
            diags.append(Diagnostic("unbound_variable", f"unbound variable: {name}", file, line, function))
        return
    if kind == "call":
        name = expr.get("name", "")
        args = expr.get("args")
        if not isinstance(args, list) or not isinstance(name, str):
            diags.append(Diagnostic("invalid_ir", "malformed call node", file, line, function))
            return
        if name not in functions_by_name:
            diags.append(Diagnostic("invalid_ir", f"call to unknown function: {name}", file, line, function))
        else:
            expected = len(functions_by_name[name]["params"])
            if len(args) != expected:
                diags.append(
                    Diagnostic(
                        "invalid_ir",
                        f"call to {name} expects {expected} args, got {len(args)}",
                        file,
                        line,
                        function,
                    )
                )
        for arg in args:
            _validate_expr(arg, allowed_vars, functions_by_name, file, line, function, diags)
        return
    if kind == "un":
        if expr.get("op") not in VALID_UN_OPS:
            diags.append(Diagnostic("invalid_ir", f"invalid unary op: {expr.get('op')!r}", file, line, function))
        _validate_expr(expr.get("arg", {}), allowed_vars, functions_by_name, file, line, function, diags)
        return
    if kind == "bin":
        op = expr.get("op")
        if op not in VALID_BIN_OPS:
            diags.append(Diagnostic("invalid_ir", f"invalid binary op: {op!r}", file, line, function))
        if op in DIV_OPS:
            right = expr.get("right", {})
            if (
                not isinstance(right, dict)
                or right.get("kind") != "int"
                or not isinstance(right.get("value"), int)
                or isinstance(right.get("value"), bool)
                or right.get("value") <= 0
            ):
                diags.append(
                    Diagnostic(
                        "unsupported_divisor",
                        "division/modulo divisor must be a positive integer literal",
                        file,
                        line,
                        function,
                    )
                )
        _validate_expr(expr.get("left", {}), allowed_vars, functions_by_name, file, line, function, diags)
        _validate_expr(expr.get("right", {}), allowed_vars, functions_by_name, file, line, function, diags)
        return
    if kind == "ite":
        for key in ("cond", "then", "else"):
            _validate_expr(expr.get(key, {}), allowed_vars, functions_by_name, file, line, function, diags)
        return
    if kind == "let":
        name = expr.get("name", "")
        if not isinstance(name, str) or not IDENT_RE.match(name) or name == "result" or name in allowed_vars:
            diags.append(Diagnostic("invalid_ir", f"invalid or shadowing local binding: {name!r}", file, line, function))
        _validate_expr(expr.get("value", {}), allowed_vars, functions_by_name, file, line, function, diags)
        _validate_expr(expr.get("body", {}), allowed_vars | {name}, functions_by_name, file, line, function, diags)
        return
    diags.append(Diagnostic("invalid_ir", f"unknown expression kind: {kind!r}", file, line, function))


def validate_function(fn: dict, functions_by_name: dict) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    file = fn.get("file", "")
    line = fn.get("line", 0)
    name = fn.get("name", "")
    if not isinstance(name, str) or not IDENT_RE.match(name):
        diags.append(Diagnostic("invalid_ir", f"invalid function name: {name!r}", file, line, name if isinstance(name, str) else None))
        return diags
    params = fn.get("params")
    if not isinstance(params, list):
        diags.append(Diagnostic("invalid_ir", "params must be a list", file, line, name))
        return diags
    param_names: list[str] = []
    for p in params:
        pname = p.get("name", "")
        if not isinstance(pname, str) or not IDENT_RE.match(pname):
            diags.append(Diagnostic("invalid_ir", f"invalid param name: {pname!r}", file, line, name))
        if pname == "result":
            diags.append(Diagnostic("invalid_ir", "param name 'result' is reserved", file, line, name))
        if p.get("type") not in VALID_TYPES:
            diags.append(Diagnostic("invalid_ir", f"invalid param type: {p.get('type')!r}", file, line, name))
        param_names.append(pname)
    if len(set(param_names)) != len(param_names):
        diags.append(Diagnostic("invalid_ir", "duplicate parameter names", file, line, name))
    if fn.get("return_type") not in VALID_TYPES:
        diags.append(Diagnostic("invalid_ir", f"invalid return type: {fn.get('return_type')!r}", file, line, name))

    for key in ("requires", "ensures"):
        if not isinstance(fn.get(key), list):
            diags.append(Diagnostic("invalid_ir", f"{key} must be a list", file, line, name))
    if not fn.get("ensures"):
        diags.append(Diagnostic("missing_contract", "function requires at least one ensures clause", file, line, name))
    if not isinstance(fn.get("body"), dict):
        diags.append(Diagnostic("invalid_ir", "body must be an expression", file, line, name))
        return diags

    for expr in fn.get("requires", []):
        _validate_expr(expr, set(param_names), functions_by_name, file, line, name, diags)
    for expr in fn.get("ensures", []):
        _validate_expr(expr, set(param_names) | {"result"}, functions_by_name, file, line, name, diags)
    _validate_expr(fn["body"], set(param_names), functions_by_name, file, line, name, diags)
    return diags


def _cycle_members(functions_by_name: dict) -> set[str]:
    graph = {
        name: {c for c in collect_callee_names(fn) if c in functions_by_name}
        for name, fn in functions_by_name.items()
    }
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    members: set[str] = set()

    def strongconnect(node: str) -> None:
        nonlocal index
        indices[node] = index
        lowlink[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in indices:
                strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])
        if lowlink[node] == indices[node]:
            component = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                component.append(w)
                if w == node:
                    break
            if len(component) > 1 or node in graph.get(node, set()):
                members.update(component)

    for name in sorted(graph):
        if name not in indices:
            strongconnect(name)
    return members


def validate_module(functions: list[dict]) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    functions_by_name: dict[str, dict] = {}
    for fn in functions:
        name = fn.get("name")
        if name in functions_by_name:
            diags.append(
                Diagnostic(
                    "invalid_ir",
                    f"duplicate function name: {name}",
                    fn.get("file", ""),
                    fn.get("line", 0),
                    name,
                )
            )
            continue
        functions_by_name[name] = fn

    cyclic = _cycle_members(functions_by_name)
    for fn in functions:
        name = fn.get("name")
        diags.extend(validate_function(fn, functions_by_name))
        if name in cyclic:
            diags.append(
                Diagnostic(
                    "unsupported_recursion",
                    f"recursion/cyclic calls are not supported: {name}",
                    fn.get("file", ""),
                    fn.get("line", 0),
                    name,
                )
            )
    return diags
