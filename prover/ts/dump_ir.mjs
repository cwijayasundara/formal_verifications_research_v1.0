// TypeScript frontend: parses a pure-subset .ts file into the shared prover IR JSON.
// Usage: node dump_ir.mjs <file.ts> [displayPath]
import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ts = require("typescript");

const file = process.argv[2];
const display = process.argv[3] || file;

function fail(message) {
  console.error(message);
  process.exit(2);
}

if (!file) fail("usage: node dump_ir.mjs <file.ts> [displayPath]");

const text = fs.readFileSync(file, "utf8");
const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);

class Unsupported extends Error {
  constructor(code, message, line) {
    super(message);
    this.code = code;
    this.line = line;
  }
}

function lineOf(node, sourceFile = sf) {
  return sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1;
}

function unsupported(code, message, node) {
  throw new Unsupported(code, message, node ? lineOf(node) : 1);
}

const intE = (value) => ({ kind: "int", value });
const boolE = (value) => ({ kind: "bool", value });
const varE = (name) => ({ kind: "var", name });
const callE = (name, args) => ({ kind: "call", name, args });
const unE = (op, arg) => ({ kind: "un", op, arg });
const binE = (op, left, right) => ({ kind: "bin", op, left, right });
const iteE = (cond, thenE, elseE) => ({ kind: "ite", cond, then: thenE, else: elseE });
const letE = (name, value, body) => ({ kind: "let", name, value, body });

const BIN_TOKENS = new Map([
  [ts.SyntaxKind.PlusToken, "+"],
  [ts.SyntaxKind.MinusToken, "-"],
  [ts.SyntaxKind.AsteriskToken, "*"],
  [ts.SyntaxKind.LessThanToken, "<"],
  [ts.SyntaxKind.LessThanEqualsToken, "<="],
  [ts.SyntaxKind.GreaterThanToken, ">"],
  [ts.SyntaxKind.GreaterThanEqualsToken, ">="],
  [ts.SyntaxKind.EqualsEqualsToken, "=="],
  [ts.SyntaxKind.EqualsEqualsEqualsToken, "=="],
  [ts.SyntaxKind.ExclamationEqualsToken, "!="],
  [ts.SyntaxKind.ExclamationEqualsEqualsToken, "!="],
  [ts.SyntaxKind.AmpersandAmpersandToken, "and"],
  [ts.SyntaxKind.BarBarToken, "or"],
]);

function typeName(typeNode) {
  if (!typeNode) return null;
  if (typeNode.kind === ts.SyntaxKind.BigIntKeyword) return "Int";
  if (typeNode.kind === ts.SyntaxKind.BooleanKeyword) return "Bool";
  return null;
}

function convertExpr(node, sourceFile = sf, lineOverride = null) {
  const failExpr = (message, code = "unsupported_expression") => {
    const line = lineOverride !== null ? lineOverride : lineOf(node, sourceFile);
    throw new Unsupported(code, message, line);
  };

  if (ts.isParenthesizedExpression(node)) {
    return convertExpr(node.expression, sourceFile, lineOverride);
  }
  if (ts.isNumericLiteral(node) || node.kind === ts.SyntaxKind.BigIntLiteral) {
    const raw = node.getText(sourceFile);
    if (/^[0-9]+n$/.test(raw)) {
      const big = BigInt(raw.slice(0, -1));
      if (big > 9007199254740991n) {
        failExpr("bigint literal exceeds the IR's safe integer encoding range");
      }
      return intE(Number(big));
    }
    failExpr("number literals are not supported; use bigint literals (e.g. 5000n)");
  }
  if (node.kind === ts.SyntaxKind.TrueKeyword || node.kind === ts.SyntaxKind.FalseKeyword) {
    return boolE(node.kind === ts.SyntaxKind.TrueKeyword);
  }
  if (ts.isIdentifier(node)) {
    if (node.text === "true") return boolE(true);
    if (node.text === "false") return boolE(false);
    return varE(node.text);
  }
  if (ts.isCallExpression(node)) {
    if (!ts.isIdentifier(node.expression)) {
      failExpr("only direct function calls are supported");
    }
    if (node.arguments.some((a) => ts.isSpreadElement(a))) {
      failExpr("spread arguments are not supported");
    }
    const name = node.expression.text;
    if (name === "floorDiv" || name === "floorMod") {
      if (node.arguments.length !== 2) {
        failExpr(`${name} expects exactly 2 arguments`, lineOverride !== null ? "malformed_contract" : "unsupported_expression");
      }
      const op = name === "floorDiv" ? "//" : "%";
      return binE(
        op,
        convertExpr(node.arguments[0], sourceFile, lineOverride),
        convertExpr(node.arguments[1], sourceFile, lineOverride),
      );
    }
    return callE(name, node.arguments.map((a) => convertExpr(a, sourceFile, lineOverride)));
  }
  if (ts.isBinaryExpression(node)) {
    const op = BIN_TOKENS.get(node.operatorToken.kind);
    if (!op) {
      failExpr(`unsupported binary operator: ${ts.SyntaxKind[node.operatorToken.kind]}`);
    }
    return binE(
      op,
      convertExpr(node.left, sourceFile, lineOverride),
      convertExpr(node.right, sourceFile, lineOverride),
    );
  }
  if (ts.isPrefixUnaryExpression(node)) {
    if (node.operator === ts.SyntaxKind.MinusToken) {
      return unE("-", convertExpr(node.operand, sourceFile, lineOverride));
    }
    if (node.operator === ts.SyntaxKind.ExclamationToken) {
      return unE("not", convertExpr(node.operand, sourceFile, lineOverride));
    }
    failExpr(`unsupported unary operator: ${ts.SyntaxKind[node.operator]}`);
  }
  if (ts.isConditionalExpression(node)) {
    return iteE(
      convertExpr(node.condition, sourceFile, lineOverride),
      convertExpr(node.whenTrue, sourceFile, lineOverride),
      convertExpr(node.whenFalse, sourceFile, lineOverride),
    );
  }
  failExpr(`unsupported expression: ${ts.SyntaxKind[node.kind]}`);
}

const CONTRACT_RE = /^\/\/@[ \t]*(requires|ensures)[ \t]*:[ \t]*(\S.*?)[ \t]*$/;
const MALFORMED_COMMENT =
  "unrecognized contract comment; expected `//@ requires: <expr>` or `//@ ensures: <expr>`";
const MISPLACED_COMMENT = "contract comments must be on their own lines directly above a function";

// True for comments that look like an attempted contract, including near misses
// such as `//@ ensure:` or `// @ensures:`. TypeScript directives are not contracts.
function looksLikeContract(comment) {
  const isBlock = comment.startsWith("/*");
  const lines = isBlock ? comment.slice(2, -2).split(/\r?\n/) : [comment.replace(/^\/+/, "")];
  return lines.some((raw, index) => {
    if (/^\s*@ts-/.test(raw)) return false;
    if (index === 0 && raw.startsWith("@")) return true;
    const body = isBlock ? raw.replace(/^[\s*]+/, "") : raw.trim();
    return (
      /^@\s*[A-Za-z]+\s*:/.test(body) ||
      /^@\s*(requires?|ensures?)\b/i.test(body) ||
      /^(requires?|ensures?)\s*:/i.test(body)
    );
  });
}

function collectContractComments() {
  const byPos = new Map();
  const visit = (node) => {
    if (node.kind >= ts.SyntaxKind.FirstJSDocNode && node.kind <= ts.SyntaxKind.LastJSDocNode) return;
    const children = node.getChildren(sf);
    if (children.length > 0) {
      children.forEach(visit);
      return;
    }
    const ranges = [
      ...(ts.getLeadingCommentRanges(text, node.getFullStart()) || []),
      ...(ts.getTrailingCommentRanges(text, node.end) || []),
    ];
    for (const range of ranges) byPos.set(range.pos, range.end);
  };
  visit(sf);
  return [...byPos]
    .sort((a, b) => a[0] - b[0])
    .map(([pos, end]) => ({
      pos,
      text: text.slice(pos, end),
      line: sf.getLineAndCharacterOfPosition(pos).line + 1,
      owned: false,
    }))
    .filter((comment) => looksLikeContract(comment.text));
}

const contractComments = collectContractComments();

function parseContractExpr(exprText, line) {
  const wrapped = `(${exprText});`;
  const csf = ts.createSourceFile("contract.ts", wrapped, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
  if (csf.parseDiagnostics && csf.parseDiagnostics.length > 0) {
    throw new Unsupported("malformed_contract", "malformed contract expression", line);
  }
  const stmt = csf.statements[0];
  if (!stmt || !ts.isExpressionStatement(stmt)) {
    throw new Unsupported("malformed_contract", "malformed contract expression", line);
  }
  return convertExpr(stmt.expression, csf, line);
}

function convertReturnExpr(node, bound) {
  if (ts.isBlock(node)) {
    if (node.statements.length !== 1) {
      unsupported("unsupported_statement", "if branches must be single return expressions", node);
    }
    return convertReturnExpr(node.statements[0], bound);
  }
  if (ts.isReturnStatement(node)) {
    if (!node.expression) {
      unsupported("unsupported_statement", "return must have a value", node);
    }
    return convertExpr(node.expression);
  }
  unsupported("unsupported_statement", "if branches must be single return expressions", node);
}

function convertBody(stmts, bound) {
  if (stmts.length === 0) {
    unsupported("unsupported_statement", "empty function body", null);
  }
  const first = stmts[0];
  if (ts.isVariableStatement(first)) {
    const flags = first.declarationList.flags;
    if ((flags & ts.NodeFlags.Let) !== 0 || (flags & ts.NodeFlags.Const) === 0) {
      unsupported("unsupported_statement", "only immutable const local bindings are supported", first);
    }
    const decls = first.declarationList.declarations;
    if (decls.length !== 1) {
      unsupported("unsupported_statement", "one declaration per statement is supported", first);
    }
    const decl = decls[0];
    if (!ts.isIdentifier(decl.name) || !decl.initializer) {
      unsupported("unsupported_statement", "only simple local bindings are supported", decl);
    }
    if (decl.type && typeName(decl.type) === null) {
      unsupported("unsupported_type", "local binding type must be bigint or boolean", decl);
    }
    const name = decl.name.text;
    if (bound.has(name) || name === "result") {
      unsupported("unsupported_statement", `local reassignment/shadowing not supported: ${name}`, decl);
    }
    const value = convertExpr(decl.initializer);
    const rest = convertBody(stmts.slice(1), new Set([...bound, name]));
    return letE(name, value, rest);
  }
  if (ts.isIfStatement(first)) {
    if (stmts.length !== 1) {
      unsupported("unsupported_statement", "if must be the final statement", first);
    }
    if (!first.elseStatement) {
      unsupported("unsupported_statement", "if must have an else branch returning an expression", first);
    }
    return iteE(
      convertExpr(first.expression),
      convertReturnExpr(first.thenStatement, bound),
      convertReturnExpr(first.elseStatement, bound),
    );
  }
  if (ts.isReturnStatement(first)) {
    if (stmts.length !== 1 || !first.expression) {
      unsupported("unsupported_statement", "return must be final and have a value", first);
    }
    return convertExpr(first.expression);
  }
  unsupported("unsupported_statement", `unsupported statement: ${ts.SyntaxKind[first.kind]}`, first);
}

function parseFunction(node) {
  const diagnostics = [];
  const name = node.name ? node.name.text : null;
  const add = (code, message, line) => {
    diagnostics.push({ code, message, file: display, line, ...(name ? { function: name } : {}) });
  };

  if (!name) {
    add("unsupported_statement", "anonymous function declarations are not supported", lineOf(node));
    return { fn: null, diagnostics };
  }
  const modifiers = node.modifiers || [];
  if (modifiers.some((m) => m.kind === ts.SyntaxKind.AsyncKeyword) || node.asteriskToken) {
    add("unsupported_statement", "async/generator functions are not supported", lineOf(node));
    return { fn: null, diagnostics };
  }

  const requires = [];
  const ensures = [];
  // Contracts are whole-line comments above the function. Every other
  // contract-like comment attached to it is an error, never a silent no-op.
  const leading = new Set((ts.getLeadingCommentRanges(text, node.getFullStart()) || []).map((r) => r.pos));
  for (const comment of contractComments) {
    if (comment.pos < node.getFullStart() || comment.pos >= node.end) continue;
    comment.owned = true;
    const line = comment.line;
    const match = CONTRACT_RE.exec(comment.text);
    if (!match) {
      add("malformed_contract", MALFORMED_COMMENT, line);
      continue;
    }
    if (!leading.has(comment.pos)) {
      add("malformed_contract", MISPLACED_COMMENT, line);
      continue;
    }
    try {
      const expr = parseContractExpr(match[2], line);
      if (match[1] === "requires") requires.push(expr);
      else ensures.push(expr);
    } catch (err) {
      if (!(err instanceof Unsupported)) throw err;
      add("malformed_contract", err.message, err.line || line);
    }
  }

  const params = [];
  const seenParams = new Set();
  for (const param of node.parameters) {
    if (param.dotDotDotToken || param.questionToken || param.initializer) {
      add("unsupported_statement", "rest/optional/default parameters are not supported", lineOf(param));
      continue;
    }
    const ptype = typeName(param.type);
    if (ptype === null) {
      add("unsupported_type", `parameter ${param.name.getText(sf)} must be annotated bigint or boolean`, lineOf(param));
    }
    if (!ts.isIdentifier(param.name)) {
      add("unsupported_statement", "parameter names must be identifiers", lineOf(param));
      continue;
    }
    const pname = param.name.text;
    if (pname === "result" || seenParams.has(pname)) {
      add("invalid_ir", `invalid or duplicate parameter name: ${pname}`, lineOf(param));
    }
    seenParams.add(pname);
    params.push({ name: pname, type: ptype || "Int" });
  }

  const returnType = typeName(node.type);
  if (returnType === null) {
    add("unsupported_type", "return type must be annotated bigint or boolean", lineOf(node));
  }
  if (ensures.length === 0 && !diagnostics.some((d) => d.code === "malformed_contract")) {
    add("missing_contract", "function requires at least one //@ ensures contract", lineOf(node));
  }

  let body = null;
  if (!node.body) {
    add("unsupported_statement", "function must have a block body", lineOf(node));
  } else {
    try {
      body = convertBody(node.body.statements, new Set(seenParams));
    } catch (err) {
      if (err instanceof Unsupported) {
        add(err.code, err.message, err.line || lineOf(node));
      } else {
        throw err;
      }
    }
  }

  if (diagnostics.length > 0 || body === null) {
    return { fn: null, diagnostics };
  }
  return {
    fn: {
      name,
      file: display,
      line: lineOf(node),
      params,
      return_type: returnType,
      requires,
      ensures,
      body,
    },
    diagnostics: [],
  };
}

const functions = [];
const diagnostics = [];
for (const stmt of sf.statements) {
  if (ts.isImportDeclaration(stmt) || ts.isImportEqualsDeclaration(stmt)) {
    diagnostics.push({
      code: "unsupported_import",
      message: "imports are not supported in the verified subset",
      file: display,
      line: lineOf(stmt),
    });
    continue;
  }
  if (ts.isFunctionDeclaration(stmt)) {
    const parsed = parseFunction(stmt);
    diagnostics.push(...parsed.diagnostics);
    if (parsed.fn && parsed.diagnostics.length === 0) {
      functions.push(parsed.fn);
    }
    continue;
  }
  diagnostics.push({
    code: "unsupported_statement",
    message: `unsupported module statement: ${ts.SyntaxKind[stmt.kind]}`,
    file: display,
    line: lineOf(stmt),
  });
}

for (const comment of contractComments) {
  if (!comment.owned) {
    diagnostics.push({
      code: "malformed_contract",
      message: CONTRACT_RE.test(comment.text) ? MISPLACED_COMMENT : MALFORMED_COMMENT,
      file: display,
      line: comment.line,
    });
  }
}

if (functions.length === 0 && diagnostics.length === 0) {
  diagnostics.push({ code: "no_functions", message: "no functions found", file: display, line: 1 });
}

process.stdout.write(JSON.stringify({ functions, diagnostics }) + "\n");
