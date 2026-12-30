"""Read the functions, imports and comments of a TypeScript file, for quality.py.

A small scanner, not the compiler: it finds where functions start and end, how many arguments they take and how
often they branch. It does not check types, and it does not read .tsx.
"""
from __future__ import annotations

import bisect
import re

BEFORE_REGEX = set("(,=:[!&|?{};+-*%~^<>")
WORDS_BEFORE_REGEX = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "instanceof", "await", "yield"}
CONTROL = {"if", "for", "while", "switch", "catch", "with"}
TYPE_WORDS = {"is", "keyof", "typeof", "readonly", "asserts", "infer", "extends", "unique", "new", "abstract"}
NAME = r"[\w$#]+"


def ts_mask(text: str) -> tuple[str, list[tuple[int, str]]]:
    """The code with the inside of strings, templates, patterns and comments blanked, at the same offsets; and the comments."""
    out, comments, nested, i, n = list(text), [], [], 0, len(text)

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    def template(k):
        """Blank from k to the end of the template or its next ${."""
        start = k
        while k < n and text[k] != "`" and text[k:k + 2] != "${":
            k += 2 if text[k] == "\\" else 1
        if k >= n:
            raise SyntaxError(f"a template on line {text.count(chr(10), 0, start) + 1} does not end")
        blank(start, k)
        if k < n and text[k] == "$":
            out[k] = " "
            nested.append(0)
            return k + 2
        return k + 1
    last, word, opened, line_end = "", "", [], False
    while i < n:
        ch, two = text[i], text[i:i + 2]
        if two in ("//", "/*"):
            end = text.find("\n" if two == "//" else "*/", i + 2)
            if end < 0 and two == "/*":
                raise SyntaxError(f"a comment that starts on line {text.count(chr(10), 0, i) + 1} does not end")
            end = n if end < 0 else end + (2 if two == "/*" else 0)
            comments.append((i, text[i:end]))
            blank(i, end)
            i = end
            continue
        if ch.isspace():
            line_end = line_end or ch == "\n"
            i += 1
            continue
        fresh_line, line_end = line_end, False
        if ch in "\"'":
            end = i + 1
            while end < n and text[end] not in (ch, "\n"):
                end += 2 if text[end] == "\\" else 1
            if text[end:end + 1] != ch:
                raise SyntaxError(f"a string that starts on line {text.count(chr(10), 0, i) + 1} does not end")
            blank(i + 1, end)
            i, last, word = end + 1, '"', ""
            continue
        if ch == "`":
            i, last, word = template(i + 1), "`", ""
            if text[i - 1:i] == "{":
                last = "{"
            continue
        if ch == "/" and (last == "" or last in BEFORE_REGEX or word in WORDS_BEFORE_REGEX):
            m = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*").match(text, i)
            if m:
                blank(i, m.end())
                out[i] = out[m.end() - 1] = '"'
                i, last, word = m.end(), '"', ""
                continue
        if nested and ch in "{}":
            if ch == "}" and nested[-1] == 0:
                nested.pop()
                i, last, word = template(i + 1), "`", ""
                if text[i - 1:i] == "{":
                    last = "{"
                continue
            nested[-1] += 1 if ch == "{" else -1
        m = re.compile(NAME).match(text, i)
        if m:
            i, last, word = m.end(), "a", m.group() if last != "." else ""
            continue
        if ch == "(":
            opened.append(word in ("if", "while", "for", "with"))
        elif ch == ")" and opened and opened.pop():
            i, last, word = i + 1, ";", ""           # a statement follows, so "/" starts a pattern
            continue
        elif ch == "!" and last and last in "a)]\"`" and word not in WORDS_BEFORE_REGEX and not fresh_line and text[i + 1:i + 2] != "=":
            i += 1                                   # "x!" is still a value
            continue
        i, last, word = i + 1, ch, ""
    return "".join(out), comments


class Scan:
    def __init__(self, text: str):
        self.text = text
        self.breaks = [i for i, ch in enumerate(text) if ch == "\n"]
        self.mask, comments = ts_mask(text)
        self.comments = [(self.line(i), comment) for i, comment in comments]
        self.pair, self.inside, self.classes, stack = {}, {}, {}, []
        for i, ch in enumerate(self.mask):
            if ch in "([{":
                self.inside[i] = stack[-1] if stack else None
                stack.append(i)
            elif ch in ")]}":
                if not stack or self.mask[stack[-1]] + ch not in ("()", "[]", "{}"):
                    raise SyntaxError(f"unmatched {ch} on line {self.line(i)}")
                self.pair[stack.pop()] = i
        if stack:
            raise SyntaxError(f"unclosed {self.mask[stack[-1]]} on line {self.line(stack[-1])}")

    def line(self, at: int) -> int:
        return bisect.bisect_left(self.breaks, at) + 1

    def skip(self, i: int) -> int:
        while i < len(self.mask) and self.mask[i].isspace():
            i += 1
        return i

    def angle(self, i: int) -> int | None:
        """The end of <...> that starts at i."""
        depth = 0
        while i < len(self.mask):
            ch = self.mask[i]
            if ch in "([{":
                i = self.pair[i]
            elif ch == "<":
                depth += 1
            elif ch == ">" and self.mask[i - 1] != "=":
                depth -= 1
                if depth == 0:
                    return i + 1
            elif ch in ";)]}":
                return None
            i += 1
        return None

    def angle_back(self, i: int) -> int:
        """The start of <...> that ends just before i; i itself if there is none."""
        depth, k = 0, i - 1
        while k >= 0:
            ch = self.mask[k]
            if ch == ">" and self.mask[k - 1] != "=":
                depth += 1
            elif ch == "<":
                depth -= 1
                if depth == 0:
                    return k
            elif ch == ";" or depth == 0:
                return i
            k -= 1
        return i

    def past_type(self, i: int, named: bool) -> int | None:
        """The "{" or "=>" after a return type that starts at i. None if this is no return type."""
        want = True
        while True:
            i = self.skip(i)
            ch, two = self.mask[i:i + 1], self.mask[i:i + 2]
            if two == "=>":
                return i
            if ch == "{" and not want:
                return i
            if ch in ("(", "[", "{") and ch:
                i = self.pair[i] + 1
                after = self.skip(i)
                if ch == "(" and named and self.mask[after:after + 2] == "=>":
                    i, want = after + 2, True             # a function type
                    continue
                want = False
            elif ch == "<":
                end = self.angle(i)
                if end is None:
                    return None
                i = end
            elif ch and ch in "|&?:":
                i, want = i + 1, True
            elif ch and ch in "'\"`":
                end = self.mask.find(ch, i + 1)
                if end < 0:
                    return None
                i, want = end + 1, False
            elif ch == "." or ch == "-":
                i += 1
            else:
                m = re.compile(NAME).match(self.mask, i)
                if not m:
                    return None
                i, want = m.end(), m.group() in TYPE_WORDS

    def expression_end(self, i: int) -> int:
        while i < len(self.mask):
            ch = self.mask[i]
            if ch in "([{":
                i = self.pair[i] + 1
                continue
            if ch in ",;)]}":
                return i
            if ch == "\n":
                before, k = self.mask[max(0, i - 400):i].rstrip()[-2:], self.skip(i)
                if before[-1:] not in tuple("=+-*/%&|?:(,.<^!~") and before != "=>" and self.mask[k:k + 1] not in tuple("+-*/%&|?:.,)]}<>=^(`[") and \
                        not re.match(r"(?:as|satisfies|in|instanceof|extends)\b", self.mask[k:k + 12]):
                    return i
            i += 1
        return i

    def type_end(self, i: int) -> int:
        """The end of a type annotation that starts at i."""
        end = self.expression_end(i)
        while i < end:
            ch = self.mask[i]
            if ch in "([{":
                i = self.pair[i]
            elif ch == "<":
                i = (self.angle(i) or i + 1) - 1
                end = max(end, self.expression_end(i + 1))
            elif ch == "=" and self.mask[i + 1:i + 2] != ">":
                return i
            i += 1
        return end

    def type_spans(self) -> list[tuple[int, int]]:
        """Where the text is a type, so that "=>" is no function: aliases, interfaces, variables and class fields."""
        spans = [(m.end(), self.type_end(m.end())) for m in re.finditer(rf"(?<![\w$.])(?:const|let|var)\s+{NAME}\s*!?\s*:", self.mask)]
        for m in re.finditer(r"(?<![\w$.])class\b(?!\s*[:,)=;}])", self.mask):
            i = m.end()
            while i < len(self.mask) and self.mask[i] not in "{;":
                i = self.angle(i) or i + 1 if self.mask[i] == "<" else self.pair[i] + 1 if self.mask[i] in "([" else i + 1
            if self.mask[i:i + 1] != "{":
                continue
            called = re.match(rf"\s+(?!extends\b|implements\b)({NAME})", self.mask[m.end():m.end() + 200])
            self.classes[i] = called.group(1) if called else "(class)"
            stop, at = self.pair[i], i + 1
            while at < stop:                         # each member of the class body
                field = re.compile(rf"\s*(?:@{NAME}\s*)?(?:{NAME}\s+)*(?:{NAME}|\[)").match(self.mask, at, stop)
                if not field:
                    at = self.pair.get(at, at) + 1
                    continue
                k = field.end()
                k = self.skip(self.pair[k - 1] + 1 if self.mask[k - 1] == "[" else k)
                k = self.skip(k + 1) if self.mask[k] in "?!" else k
                if self.mask[k] == ":":
                    end = self.type_end(k + 1)
                    spans.append((k, end))
                    k = end
                while k < stop and self.mask[k] not in ";\n":
                    k = self.pair[k] + 1 if self.mask[k] in "([{" else self.angle(k) or k + 1 if self.mask[k] == "<" else k + 1
                at = k + 1
        for m in re.finditer(rf"(?<![\w$.])(interface|type)\s+{NAME}\s*(?=[<={{]|extends\b)", self.mask):
            i = m.end()
            if self.mask[i] == "<":
                i = self.skip(self.angle(i) or i)
            if m.group(1) == "interface":
                while i < len(self.mask) and self.mask[i] != "{":
                    i = (self.angle(i) or i + 1) if self.mask[i] == "<" else i + 1
                if i < len(self.mask):
                    spans.append((m.start(), self.pair[i] + 1))
            elif self.mask[i] == "=":
                spans.append((m.start(), self.type_end(self.skip(i + 1))))
        return spans

    def argument_types(self, a: int, b: int) -> list[tuple[int, int]]:
        spans, i = [], a
        while i < b:
            if self.mask[i] in "([{":
                i = self.pair[i]
            elif self.mask[i] == ":":
                end = min(b, self.type_end(i + 1))
                spans.append((i, end))
                i = end
                if self.mask[i] != "=":
                    continue
            if self.mask[i] == "=":                  # a default value, up to the next argument
                i = self.expression_end(i + 1)
                continue
            i += 1
        return spans

    def arguments(self, a: int, b: int) -> int:
        count, start, i = 0, a, a
        while i <= b:
            ch = self.mask[i]
            if i == b or ch == ",":
                part = self.mask[start:i].strip()
                count += bool(part) and not re.match(r"this\s*:", part)
                start = i + 1
            elif ch in "([{":
                i = self.pair[i]
            elif ch == "<" and re.match(r"[\w$]", self.mask[i - 1]):
                i = (self.angle(i) or i + 1) - 1
            i += 1
        return count

    def named(self, at: int, typed: dict[int, int]) -> str:
        """The name that an arrow or function expression starting at "at" is given."""
        low = max(0, at - 400)
        head = self.mask[low:at].rstrip()
        if re.search(r"(?<![\w$.])async$", head):
            head = head[:-5].rstrip()
        if head.endswith("="):
            start = typed.get(low + len(head) - 1)   # skip the type in "name: type ="
            head = self.mask[max(0, start - 400):start] if start is not None else head[:-1]
        elif not head.endswith(":"):
            return "(anonymous)"
        m = re.search(rf"({NAME})\s*[?!]?\s*:?\s*$", head[-200:])
        return m.group(1) if m else "(anonymous)"

    def functions(self) -> list[dict]:
        found, arrows, typed, is_type = [], set(), {}, bytearray(len(self.mask) + 1)

        def mark(spans):
            for a, b in spans:
                if b > a:
                    is_type[a:b] = b"\x01" * (min(b, len(is_type)) - a)
                    typed[b] = min(a, typed.get(b, a))

        def add(name, start, end, args, body):
            end = start + len(self.mask[start:end].rstrip())
            found.append({"name": name, "line": self.line(start), "head": self.line(body), "end": self.line(max(start, end - 1)),
                          "args": args, "span": (start, end)})
        mark(self.type_spans())
        for o, c in sorted(self.pair.items()):
            if self.mask[o] != "(" or is_type[o]:
                continue
            low = max(0, o - 2000)
            before = self.mask[low:o].rstrip()
            generic = o
            if before.endswith(">") and not before.endswith("=>"):
                generic = max(low, self.angle_back(low + len(before)))
                before = self.mask[low:generic].rstrip()
            m = re.search(rf"({NAME}|[\"'\]])$", before)
            word = m.group(1) if m else ""
            keyword = re.search(rf"(?<![\w$.])function\s*(?:\*\s*)?(?:{NAME})?$", before)
            colon = after = self.skip(c + 1)
            if self.mask[after:after + 1] == ":":
                after = self.past_type(after + 1, bool(word) and word not in ("async", "return"))
                if after is None:                     # an overload has no body, only types
                    stop = self.type_end(colon + 1)
                    if word and "?" not in before.rsplit("\n", 1)[-1] and self.mask[stop:stop + 1] in (";", "\n"):
                        mark(self.argument_types(o + 1, c))
                    continue
            if self.mask[after:after + 2] == "=>":
                arrows.add(after)
                if before.endswith("<"):
                    continue
                name, start, body = self.named(generic, typed), o, self.skip(after + 2)
                end = self.pair[body] + 1 if self.mask[body:body + 1] == "{" else self.expression_end(body)
            elif self.mask[after:after + 1] == "{" and (word or keyword):
                body, end = after, self.pair[after] + 1
                if keyword:
                    start = low + keyword.start()
                    name = self.named(start, typed) if word in ("", "function") else word
                elif word in CONTROL and self.inside[o] not in self.classes or word == "async" or before.endswith("." + word) \
                        or re.search(r"\bextends\s+[\w$.]+$", before):
                    continue
                else:
                    name, start = {'"': "(quoted)", "'": "(quoted)", "]": "(computed)"}.get(word, word), low + m.start()
            else:
                continue
            mark([(colon, after), *self.argument_types(o + 1, c)])
            add(name, start, end, self.arguments(o + 1, c), body)
        for m in re.finditer(rf"(?<![\w$.])({NAME})\s*=>", self.mask):
            if m.end() - 2 in arrows or is_type[m.end() - 2]:
                continue
            body = self.skip(m.end())
            end = self.pair[body] + 1 if self.mask[body:body + 1] == "{" else self.expression_end(body)
            add(self.named(m.start(), typed), m.start(), end, 1, body)
        return self.finish(found, is_type)

    def finish(self, found: list[dict], is_type: bytearray) -> list[dict]:
        """Count branches, and put the class or function around each function in its name."""
        plain = "".join(" " if t else ch for ch, t in zip(self.mask, is_type))        # a "?" in a type is no branch
        around = [(i, self.pair[i] + 1, name, None) for i, name in self.classes.items()] + [(*f["span"], f["name"], f) for f in found]
        out, open_now = [], []
        for start, end, name, f in sorted(around, key=lambda x: (x[0], -x[1])):
            while open_now and open_now[-1][0] <= start:
                open_now.pop()
            open_now.append((end, name))
            if f:
                body = plain[start + (len(f["name"]) if f["name"] in CONTROL else 0):end]      # a method may be called "catch"
                score = 1 + len(re.findall(r"(?<![.\w$#])(?:if|for|while|case|catch)\b(?!\s*(?:[:,;=)}?]|\(\s*\)))", body)) \
                    + len(re.findall(r"&&|\|\||\?\?", body)) + len(re.findall(r"(?<!\?)\?(?!\?)(?!\.\D)(?!\s*[:,)=;}\]])", body))
                out.append({**f, "name": ".".join(n for _, n in open_now), "score": score})
        return out

    def imports(self) -> list[dict]:
        out, deep = [], bytearray(len(self.mask))
        for a, b in self.pair.items():
            if self.inside[a] is None:
                deep[a:b] = b"\x01" * (b - a)
        for m in re.finditer(r"(?<![\w$.])(?:(?:import|export)\b([^;\"'()=]*?)\bfrom\s*|import\s*|(?:import|require)\s*\(\s*)([\"'])", self.mask):
            end = self.mask.find(m.group(2), m.end())
            clause = m.group(1)
            named = re.fullmatch(r"\s*\{(.*)\}\s*", clause or "", re.S)
            typed = clause is not None and (re.match(r"\s*type\s+[\w{*]", clause) is not None and not re.match(r"\s*type\s+from\b", clause)
                                            or bool(named and named.group(1).strip())
                                            and all(re.match(r"type\s+\w", p.strip()) for p in named.group(1).split(",") if p.strip()))
            top = not deep[m.start()]
            out.append({"line": self.line(m.start()), "end": self.line(m.end()), "base": self.text[m.end():end], "runs": top and not typed})
        return out


def read_typescript(text: str) -> dict:
    scan = Scan(text)
    return {"functions": scan.functions(), "imports": scan.imports(), "comments": scan.comments}
