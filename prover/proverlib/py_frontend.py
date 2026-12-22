"""Python AST frontend: extracts pure-subset functions with contracts into the shared IR."""

import ast
from pathlib import Path

from proverlib.ir import (
    Diagnostic,
    bin_e,
    bool_e,
    call_e,
    int_e,
    ite_e,
    let_e,
    un_e,
    var_e,
)

TYPE_MAP = {"int": "Int", "bool": "Bool"}
BIN_OPS = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.FloorDiv: "//",
    ast.Mod: "%",
}
CMP_OPS = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
}


class _Unsupported(Exception):
    def __init__(self, code: str, message: str, node):
        super().__init__(message)
        self.code = code
        self.message = message
        self.node = node

    @property
    def line(self) -> int:
        return getattr(self.node, "lineno", 1) or 1


def _convert_expr(node) -> dict:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return bool_e(node.value)
        if isinstance(node.value, int):
            return int_e(node.value)
        raise _Unsupported("unsupported_expression", f"unsupported literal: {node.value!r}", node)
    if isinstance(node, ast.Name):
        return var_e(node.id)
    if isinstance(node, ast.BinOp):
        op = BIN_OPS.get(type(node.op))
        if op is None:
            raise _Unsupported("unsupported_expression", f"unsupported binary operator: {type(node.op).__name__}", node)
        return bin_e(op, _convert_expr(node.left), _convert_expr(node.right))
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.USub):
            return un_e("-", _convert_expr(node.operand))
        if isinstance(node.op, ast.Not):
            return un_e("not", _convert_expr(node.operand))
        raise _Unsupported("unsupported_expression", f"unsupported unary operator: {type(node.op).__name__}", node)
    if isinstance(node, ast.BoolOp):
        op = "and" if isinstance(node.op, ast.And) else "or" if isinstance(node.op, ast.Or) else None
        if op is None:
            raise _Unsupported("unsupported_expression", "unsupported boolean operator", node)
        result = _convert_expr(node.values[0])
        for value in node.values[1:]:
            result = bin_e(op, result, _convert_expr(value))
        return result
    if isinstance(node, ast.Compare):
        parts = []
        left = _convert_expr(node.left)
        for op_node, comparator in zip(node.ops, node.comparators):
            op = CMP_OPS.get(type(op_node))
            if op is None:
                raise _Unsupported("unsupported_expression", f"unsupported comparison: {type(op_node).__name__}", node)
            right = _convert_expr(comparator)
            parts.append(bin_e(op, left, right))
            left = right
        result = parts[0]
        for part in parts[1:]:
            result = bin_e("and", result, part)
        return result
    if isinstance(node, ast.IfExp):
        return ite_e(_convert_expr(node.test), _convert_expr(node.body), _convert_expr(node.orelse))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise _Unsupported("unsupported_expression", "only direct function calls are supported", node)
        name = node.func.id
        if name in ("floorDiv", "floorMod"):
            if len(node.args) != 2:
                raise _Unsupported("malformed_contract", f"{name} expects exactly 2 arguments", node)
            op = "//" if name == "floorDiv" else "%"
            return bin_e(op, _convert_expr(node.args[0]), _convert_expr(node.args[1]))
        return call_e(name, [_convert_expr(arg) for arg in node.args])
    raise _Unsupported("unsupported_expression", f"unsupported expression: {type(node).__name__}", node)


def _convert_body(stmts: list, bound: set[str], fn_line: int):
    if not stmts:
        raise _Unsupported("unsupported_statement", "empty function body", _LineNode(fn_line))
    first = stmts[0]
    if isinstance(first, ast.Assign):
        if len(first.targets) != 1 or not isinstance(first.targets[0], ast.Name):
            raise _Unsupported("unsupported_statement", "only simple local assignment is supported", first)
        name = first.targets[0].id
        if name in bound or name == "result":
            raise _Unsupported("unsupported_statement", f"local reassignment/shadowing not supported: {name}", first)
        value = _convert_expr(first.value)
        rest = _convert_body(stmts[1:], bound | {name}, fn_line)
        return let_e(name, value, rest)
    if isinstance(first, ast.If):
        if len(stmts) != 1:
            raise _Unsupported("unsupported_statement", "if must be the final statement", first)
        if (
            len(first.body) != 1
            or not isinstance(first.body[0], ast.Return)
            or first.body[0].value is None
            or len(first.orelse) != 1
            or not isinstance(first.orelse[0], ast.Return)
            or first.orelse[0].value is None
        ):
            raise _Unsupported("unsupported_statement", "if branches must be single return expressions", first)
        return ite_e(
            _convert_expr(first.test),
            _convert_expr(first.body[0].value),
            _convert_expr(first.orelse[0].value),
        )
    if isinstance(first, ast.Return):
        if len(stmts) != 1 or first.value is None:
            raise _Unsupported("unsupported_statement", "return must be final and have a value", first)
        return _convert_expr(first.value)
    raise _Unsupported("unsupported_statement", f"unsupported statement: {type(first).__name__}", first)


class _LineNode:
    def __init__(self, line: int):
        self.lineno = line


def _annotation_type(node) -> str | None:
    if node is None:
        return None
    if isinstance(node, ast.Name):
        return TYPE_MAP.get(node.id)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return TYPE_MAP.get(node.value)
    return None


def _parse_function(node: ast.FunctionDef, display_path: str):
    diags: list[Diagnostic] = []

    def add(code: str, message: str, line: int | None = None):
        diags.append(
            Diagnostic(
                code,
                message,
                display_path,
                line if line is not None else node.lineno,
                node.name,
            )
        )

    if isinstance(node, ast.AsyncFunctionDef):
        add("unsupported_statement", "async functions are not supported")
        return None, diags

    requires_text: list[tuple[str, int]] = []
    ensures_text: list[tuple[str, int]] = []
    for deco in node.decorator_list:
        if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Name):
            add("unsupported_decorator", "only @requires(\"...\") and @ensures(\"...\") decorators are supported", deco.lineno)
            continue
        dname = deco.func.id
        if dname not in ("requires", "ensures"):
            add("unsupported_decorator", f"unsupported decorator: {dname}", deco.lineno)
            continue
        if (
            len(deco.args) != 1
            or deco.keywords
            or not isinstance(deco.args[0], ast.Constant)
            or not isinstance(deco.args[0].value, str)
        ):
            add("malformed_contract", f"@{dname} expects exactly one string literal argument", deco.lineno)
            continue
        entry = (deco.args[0].value, deco.lineno)
        if dname == "requires":
            requires_text.append(entry)
        else:
            ensures_text.append(entry)

    args_node = node.args
    if (
        args_node.posonlyargs
        or args_node.kwonlyargs
        or args_node.vararg
        or args_node.kwarg
        or args_node.defaults
        or args_node.kw_defaults
    ):
        add("unsupported_statement", "positional/keyword-only, varargs, kwargs, and defaults are not supported")

    params = []
    seen_params: set[str] = set()
    for arg in args_node.args:
        ptype = _annotation_type(arg.annotation)
        if ptype is None:
            add("unsupported_type", f"parameter {arg.arg!r} must be annotated int or bool", arg.lineno)
        if arg.arg == "result" or arg.arg in seen_params:
            add("invalid_ir", f"invalid or duplicate parameter name: {arg.arg}", arg.lineno)
        seen_params.add(arg.arg)
        params.append({"name": arg.arg, "type": ptype or "Int"})

    return_type = _annotation_type(node.returns)
    if return_type is None:
        add("unsupported_type", "return type must be annotated int or bool", node.lineno)

    def parse_contracts(entries: list[tuple[str, int]]) -> list[dict]:
        exprs = []
        for text, line in entries:
            try:
                parsed = ast.parse(text, mode="eval")
            except SyntaxError as exc:
                add("malformed_contract", f"syntax error in contract: {exc.msg}", line)
                continue
            try:
                exprs.append(_convert_expr(parsed.body))
            except _Unsupported as exc:
                add("malformed_contract", exc.message, line)
        return exprs

    requires = parse_contracts(requires_text)
    ensures = parse_contracts(ensures_text)
    if not ensures_text:
        add("missing_contract", "function requires at least one @ensures contract")

    body = None
    try:
        body = _convert_body(node.body, set(seen_params), node.lineno)
    except _Unsupported as exc:
        add(exc.code, exc.message, exc.line)

    if diags or body is None:
        return None, diags

    fn = {
        "name": node.name,
        "file": display_path,
        "line": node.lineno,
        "params": params,
        "return_type": return_type,
        "requires": requires,
        "ensures": ensures,
        "body": body,
    }
    return fn, []


def parse_source(source: str, display_path: str) -> tuple[list[dict], list[Diagnostic]]:
    diagnostics: list[Diagnostic] = []
    functions: list[dict] = []
    try:
        tree = ast.parse(source, filename=display_path)
    except SyntaxError as exc:
        return [], [Diagnostic("malformed_source", str(exc.msg), display_path, exc.lineno or 1)]

    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "proverlib.contracts":
            if all(alias.name in ("requires", "ensures") for alias in node.names):
                continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            diagnostics.append(
                Diagnostic("unsupported_import", "imports are not supported in the verified subset", display_path, node.lineno)
            )
            continue
        if isinstance(node, ast.AsyncFunctionDef):
            diagnostics.append(
                Diagnostic("unsupported_statement", "async functions are not supported", display_path, node.lineno, node.name)
            )
            continue
        if not isinstance(node, ast.FunctionDef):
            diagnostics.append(
                Diagnostic(
                    "unsupported_statement",
                    f"unsupported module statement: {type(node).__name__}",
                    display_path,
                    getattr(node, "lineno", 1),
                )
            )
            continue
        fn, fn_diags = _parse_function(node, display_path)
        diagnostics.extend(fn_diags)
        if fn is not None and not fn_diags:
            functions.append(fn)

    if not functions and not diagnostics:
        diagnostics.append(Diagnostic("no_functions", "no functions found", display_path, 1))
    return functions, diagnostics


def parse_file(path: str, display_path: str | None = None) -> tuple[list[dict], list[Diagnostic]]:
    display = display_path if display_path is not None else path
    text = Path(path).read_text(encoding="utf-8")
    return parse_source(text, display)
