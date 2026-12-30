"""Small changes to a web page, to see whether the browser tests would notice a broken one.

A change takes out a control, an attribute that switches one off or names it, the text of an element with an id or a
role, a script, or an event listener, or alters a number or comparison in a script. Pages are found in .html files and in
the strings of Python, TypeScript and JavaScript. HTML that is put together from pieces is only seen where one string
holds a whole tag. verify.py tries each change on a copy and runs the browser tests. Standard library only.
"""
from __future__ import annotations

import difflib
import io
import re
import tokenize
from html.parser import HTMLParser

import prove
import test_gap

PAGE_LIMIT = 12                                      # the most changes tried in one page file
WAIT = 10.0                                          # seconds a browser test gets on top of its usual time; an expect waits 5
SCRIPT = "take out script"                           # any test that loads a page can notice this one
CONTROLS = {"button", "input", "select", "textarea", "form", "a"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
NO_TEXT = {"script", "style", "template", "head", "title"}                # what they hold is not text on the page
SWITCH = re.compile(r"disabled|required|hidden|aria-(?:label|disabled)", re.I)
# One attribute, or a value the code puts there: {'disabled' if taken else ''}. A quote may be escaped.
ATTRIBUTE = re.compile(r"""\s*\$?\{(?P<code>[^{}]*)\}|[\s/]+(?P<name>[^\s=>/"'{}]+)(?:\s*=\s*(?:\\?"[^"]*"|\\?'[^']*'|[^\s>]+))?""")
IN_CODE = re.compile(r"""["'`]\s*(disabled|required|hidden|aria-(?:label|disabled))\b""", re.I)
# What "..." % values fills in. "%.0s" takes a value and prints nothing; a * takes one more.
PLACEHOLDER = re.compile(r"%(\([^()]*\))?[-#0 +]*(\*|\d+)?(?:\.(\*|\d+))?[hlL]?[diouxXeEfFgGcrsa]")
BUILDS = re.compile(r"""<[/!]?(?:[A-Za-z{%$]|["'`])""")                   # part of a tag in a string
MADE = re.compile(r"\bcreateElement(?:NS)?\b")
DOM = re.compile(r"\bcreateElement\s*\(|\b(?:innerHTML|outerHTML|insertAdjacentHTML)\b")
LISTENER = re.compile(r"(?<![\w$])addEventListener\s*\(")
Change = tuple[int, int, str, str, int]


class _Page(HTMLParser):
    """The changes in one piece of HTML, as (start, end, new text, label)."""

    def __init__(self, text: str):
        super().__init__()
        self.text, self.found, self.open, self.runs, self.scripts = text, [], [], True, []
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
            self.found.append((start, end, "", SCRIPT if tag == "script" else f"take out {tag}"))

    def handle_starttag(self, tag, attrs):
        raw, start = self.get_starttag_text(), self.at()
        end = start + len(raw)
        for m in ATTRIBUTE.finditer(raw, 1 + len(tag)):
            inside = IN_CODE.search(m["code"] or "")
            name = inside[1] if inside else m["name"] or ""
            if SWITCH.fullmatch(name):
                self.found.append((start + m.start(), start + m.end(), "", f"take out {name.lower()}"))
        if tag == "script":                          # not one that only holds data
            self.runs = bool(re.search(r"^$|module|javascript", dict(attrs).get("type") or ""))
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
        if tag == "script" and self.runs:
            self.scripts.append((inner, close))
            self.found += [(inner + a, inner + b, new, said) for a, b, new, said in _script(self.text[inner:close])]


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


def _mask(code: str) -> str:
    """The code, as long as it was, without what its strings and comments say."""
    mask = list(code)
    for a, b in _literals(code):
        mask[a:b] = [c if c == "\n" else " " for c in mask[a:b]]
    return "".join(mask)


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
    mask, out = _mask(code), []
    for m in LISTENER.finditer(mask):
        depth, end = 1, m.end()
        while end < len(mask) and depth:
            depth += (mask[end] in "([{") - (mask[end] in ")]}")
            end += 1
        if not depth:
            out.append((_receiver(mask, m.start()), end, "void 0", "take out addEventListener"))
    return out


def _strings(text: str, rel: str) -> list[tuple[int, int]]:
    return _python_strings(text) if rel.endswith(".py") else [(a, b) for a, b in _literals(text) if text[a] in "\"'`"]


def _html(text: str, pieces: list[tuple[int, int]]) -> list[tuple[int, int, str, str]]:
    return [(a + start, a + end, new, said) for a, b in pieces if "<" in text[a:b] for start, end, new, said in _Page(text[a:b]).found]


def _script(code: str, numbers: bool = True) -> list[tuple[int, int, str, str]]:
    """The changes in a script: its HTML, its listeners, and its numbers and comparisons."""
    out = _html(code, _strings(code, ".js")) + _listeners(code)
    return out + [c[:4] for c in test_gap.changes(code, ".js", set(range(1, code.count("\n") + 2)), len(code))] if numbers else out


def _filled(text: str, change: tuple[int, int, str, str]) -> tuple[int, int, str, str] | None:
    """The change for a Python string that values may be filled into. Without its placeholders the page would only stop with an error."""
    start, end, new, said = change
    if not said and ("%" in text[start:end] + new or text[start - 1] == "{" and text[end:end + 1] in ("}", ":", "!", ".", "[")):
        return None                                  # %% in a script, or the number in {0}
    kept = "".join("%.0s" * ((m[2] == "*") + (m[3] == "*")) + f"%{m[1] or ''}.0s" for m in PLACEHOLDER.finditer(text, start, end))
    return start, end, new + kept, said


def _all(text: str, rel: str) -> list[Change]:
    if rel.endswith(".html"):
        found = _html(text, [(0, len(text))])
    elif rel.endswith(".py"):
        found = [c for change in _html(text, _strings(text, rel)) for c in [_filled(text, change)] if c]
    else:
        found = _script(text, numbers=rel.endswith(".js"))                # for .ts, the check on the code tries the numbers
    return sorted((*c, text.count("\n", 0, c[0]) + 1) for c in set(found))


def _spread(found: list[Change], limit: int) -> list[Change]:
    return found if len(found) <= limit else [found[i * len(found) // limit] for i in range(limit)]


def changes(text: str, rel: str, limit: int) -> list[Change]:
    """Changes to the page in a file, spread over it: (start, end, new text, label, line), like test_gap.changes."""
    return _spread(_all(text, rel), limit)


def texts(text: str, rel: str) -> list[Change]:
    """Each text in Python or TypeScript code made empty, without docstrings and the names of imported files."""
    out = []
    for a, b in _strings(text, rel):
        prefix = re.match(r"[A-Za-z]*", text[a:b])[0].lower()
        if text[a + len(prefix):b].strip("\"'`") and not (rel.endswith(".ts") and re.search(r"(?:\bfrom|\bimport|\brequire)\s*\(?\s*$", text[max(0, a - 40):a])):
            out.append((a, b, 'b""' if "b" in prefix else '""', "", text.count("\n", 0, a) + 1))
    return out


def _fresh(text: str, before: str | None) -> set[int]:
    """The lines that are new or changed since before."""
    blocks = difflib.SequenceMatcher(None, before.split("\n"), text.split("\n"), autojunk=False).get_opcodes() if before is not None else [("insert", 0, 0, 0, text.count("\n") + 1)]
    return {n + 1 for kind, _, _, a, b in blocks if kind != "equal" for n in range(a, b)}


def made(text: str, rel: str, before: str | None) -> tuple[list[int], list[int]]:
    """The lines where a script makes elements with createElement, which no change here takes out: (new since before, older)."""
    scripts = [] if rel.endswith((".html", ".py")) else [(0, len(text))]
    pieces = [(0, len(text))] if rel.endswith(".html") else _strings(text, rel)
    scripts += [(a + start, a + end) for a, b in pieces if "<" in text[a:b] for start, end in _Page(text[a:b]).scripts]
    lines = {text.count("\n", 0, start + m.start()) + 1 for start, end in scripts for m in MADE.finditer(_mask(text[start:end]))}
    fresh = _fresh(text, before)
    return sorted(lines & fresh), sorted(lines - fresh)


def split(text: str, rel: str, limit: int, before: str | None) -> tuple[list[Change], list[Change]]:
    """(changes on lines that are new since before, changes on lines that were there), at most limit together, new lines first."""
    if before is None:
        return changes(text, rel, limit), []
    fresh = _fresh(text, before)
    new, old = [], []
    for c in _all(text, rel):
        (new if fresh & set(range(c[4], text.count("\n", 0, c[1]) + 2)) else old).append(c)
    new = _spread(new, limit)
    return new, _spread(old, limit - len(new)) if len(new) < limit else []


def builds(text: str, rel: str) -> bool:
    """Whether Python or TypeScript code looks like it builds a page: a string holds part of a tag, or it makes elements."""
    return any(BUILDS.search(text[a:b]) for a, b in _strings(text, rel)) or rel.endswith(".ts") and bool(DOM.search(_mask(text)))


def times(seconds: float, tests: int) -> tuple[float, float]:
    """(the limit for a run of browser tests on a changed page, the limit for each test), from how long a run took before.

    A click on a control that is gone waits until its test runs out of time. Each test must get that far, so that one of
    them does not hide what the next would notice.
    """
    each = WAIT + 3 * seconds
    return 10 + 5 * seconds + each * tests, each
