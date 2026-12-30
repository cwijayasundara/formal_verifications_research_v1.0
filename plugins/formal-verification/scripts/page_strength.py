"""Small changes to a web page, to see whether the browser tests would notice a broken one.

A change takes out a control, an attribute that switches one off or describes it, the text of an element with an id or
a role, a script, or an event listener. Pages are found in .html files and in the strings of Python, TypeScript and
JavaScript. HTML that is put together from pieces is only seen where one string holds a whole tag. verify.py tries
each change on a copy and runs the browser tests. Standard library only.
"""
from __future__ import annotations

import io
import re
import tokenize
from html.parser import HTMLParser

import prove
import test_gap

PAGE_LIMIT = 12                                      # the most changes tried in one page file
CONTROLS = {"button", "input", "select", "textarea", "form", "a"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
NO_TEXT = {"script", "style", "template", "head", "title"}                # what they hold is not text on the page
SWITCH = re.compile(r"disabled|required|hidden|aria-[\w-]+", re.I)
# One attribute, or a value the code puts there: {'disabled' if taken else ''}. A quote may be escaped.
ATTRIBUTE = re.compile(r"""\s*\$?\{(?P<code>[^{}]*)\}|[\s/]+(?P<name>[^\s=>/"'{}]+)(?:\s*=\s*(?:\\?"[^"]*"|\\?'[^']*'|[^\s>]+))?""")
IN_CODE = re.compile(r"""["'`]\s*(disabled|required|hidden|aria-[\w-]+)\b""", re.I)
LISTENER = re.compile(r"(?<![\w$])addEventListener\s*\(")
Change = tuple[int, int, str, str, int]


class _Page(HTMLParser):
    """The changes in one piece of HTML, as (start, end, new text, label)."""

    def __init__(self, text: str):
        super().__init__()
        self.text, self.found, self.open = text, [], []
        self.lines = [0, *(m.end() for m in re.finditer("\n", text))]
        self.feed(text)
        self.close()
        for tag, start, end, *_ in self.open:        # never closed, so only the tag itself can go
            self.take_out(tag, start, end)

    def at(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def take_out(self, tag: str, start: int, end: int) -> None:
        if tag in CONTROLS or tag == "script":
            self.found.append((start, end, "", f"take out {tag}"))

    def handle_starttag(self, tag, attrs):
        raw, start = self.get_starttag_text(), self.at()
        end = start + len(raw)
        for m in ATTRIBUTE.finditer(raw, 1 + len(tag)):
            inside = IN_CODE.search(m["code"] or "")
            name = inside[1] if inside else m["name"] or ""
            if SWITCH.fullmatch(name):
                self.found.append((start + m.start(), start + m.end(), "", f"take out {name.lower()}"))
        named = any(k in ("id", "role") for k, _ in attrs) and tag not in NO_TEXT
        if named or tag in CONTROLS or tag == "script":
            for outer in self.open:
                outer[4] = True
        if tag in VOID:
            self.take_out(tag, start, end)
        else:
            self.open.append([tag, start, end, named, False])         # the last says whether it holds something that is changed by itself

    def handle_startendtag(self, tag, attrs):        # <button/> opens a button like <button>
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag not in (o[0] for o in self.open):
            return
        close = self.at()
        end = self.text.find(">", close) + 1 or len(self.text)
        while True:
            name, start, inner, named, full = self.open.pop()
            if name == tag:
                break
            self.take_out(name, start, inner)
        self.take_out(tag, start, end)
        if named and not full and self.text[inner:close].strip():
            self.found.append((inner, close, "", f"empty the text of {tag}"))

    def handle_data(self, data):
        if self.open and self.open[-1][0] == "script" and data.strip():
            start = self.at()
            self.found += [(start + a, start + b, new, said) for a, b, new, said in _listeners(data)]


def _template_end(text: str, i: int) -> int:
    """Where the template that starts at i ends. It can hold code, and that code can hold templates."""
    i += 1
    while i < len(text) and text[i] != "`":
        if text.startswith("${", i):
            depth, i = 1, i + 2
            while i < len(text) and depth:
                end = _literal_end(text, i)
                if end:
                    i = end
                else:
                    depth += (text[i] == "{") - (text[i] == "}")
                    i += 1
        else:
            i += 2 if text[i] == "\\" else 1
    return min(i + 1, len(text))


def _literal_end(text: str, i: int) -> int:
    """Where the comment, string, template or regular expression that starts at i ends; 0 when none does."""
    if text[i] == "`":
        return _template_end(text, i)
    m = prove.LITERALS.match(text, i)
    return m.end() if m else 0


def _literals(text: str) -> list[tuple[int, int]]:
    out, i = [], 0
    while i < len(text):
        end = _literal_end(text, i)
        if end:
            out.append((i, end))
        i = end or i + 1
    return out


def _python_strings(text: str) -> list[tuple[int, int]]:
    """Every string that is used. One that stands alone, such as a docstring, shows nothing to anybody."""
    lines, out, depth, start, alone = [0, *(m.end() for m in re.finditer("\n", text))], [], 0, 0, True
    try:
        for t in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tokenize.tok_name[t.type]
            a, b = (lines[min(row, len(lines)) - 1] + column for row, column in (t.start, t.end))
            if kind.endswith("STRING_START"):
                start = start if depth else a
                depth += 1
            elif kind.endswith("STRING_END"):
                depth -= 1
            if depth == 0 and (kind == "STRING" or kind.endswith("STRING_END")) and not alone:
                out.append((a if kind == "STRING" else start, b))
            if depth == 0 and kind not in ("NL", "COMMENT"):
                alone = kind in ("NEWLINE", "INDENT", "DEDENT", "ENCODING")
    except (tokenize.TokenError, SyntaxError):
        return []
    return out


def _receiver(mask: str, i: int) -> int:
    """Where the expression before .addEventListener starts, such as document.querySelector(...)."""
    while i:
        ch = mask[i - 1]
        if ch in ")]":
            depth = 0
            while i:
                i -= 1
                depth += (mask[i] in ")]") - (mask[i] in "([")
                if not depth:
                    break
        elif ch.isalnum() or ch in "_$.?!":
            i -= 1
        elif ch.isspace() and (mask.startswith((".", "?."), i) or mask[:i].rstrip().endswith(".")):
            i = len(mask[:i].rstrip())
        else:
            break
    return i


def _listeners(code: str) -> list[tuple[int, int, str, str]]:
    """Each addEventListener call. "void 0" does nothing and fits wherever a call does, as after if (...)."""
    mask = list(code)
    for a, b in _literals(code):
        mask[a:b] = [c if c == "\n" else " " for c in mask[a:b]]
    mask, out = "".join(mask), []
    for m in LISTENER.finditer(mask):
        depth, end = 1, m.end()
        while end < len(mask) and depth:
            depth += (mask[end] in "([{") - (mask[end] in ")]}")
            end += 1
        if not depth:
            out.append((_receiver(mask, m.start()), end, "void 0", "take out addEventListener"))
    return out


def changes(text: str, rel: str, limit: int) -> list[Change]:
    """Changes to the page in a file, spread over it: (start, end, new text, label, line), like test_gap.changes."""
    if rel.endswith(".html"):
        pieces = [(0, len(text))]
    elif rel.endswith(".py"):
        pieces = _python_strings(text)
    else:
        pieces = [(a, b) for a, b in _literals(text) if text[a] in "\"'`"]
    found = {(a + start, a + end, new, said) for a, b in pieces if "<" in text[a:b] for start, end, new, said in _Page(text[a:b]).found}
    if rel.endswith((".js", ".ts")):
        found |= set(_listeners(text))
    out = [(*c, text.count("\n", 0, c[0]) + 1) for c in found]
    if rel.endswith(".js"):                          # for .ts, the check on the code tries these
        out += test_gap.changes(text, rel, set(range(1, text.count("\n") + 2)), len(text))
    out.sort()
    return out if len(out) <= limit else [out[i * len(out) // limit] for i in range(limit)]
