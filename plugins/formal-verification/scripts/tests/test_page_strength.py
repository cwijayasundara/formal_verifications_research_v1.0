#!/usr/bin/env python3
"""Tests for the small changes to a page: what is taken out, and that the rest of the file stays as it was."""
from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import page_strength  # noqa: E402

TWO = '<button id="a">Go</button><button>No</button>'


class ChangesTests(unittest.TestCase):
    def after(self, text, label, rel="page.html", limit=99):
        """The file after each change with this label."""
        return [text[:a] + new + text[b:] for a, b, new, said, _ in page_strength.changes(text, rel, limit) if said == label]

    def labels(self, text, rel="page.html"):
        return sorted(c[3] for c in page_strength.changes(text, rel, 99))

    def test_takes_out_each_button(self):
        self.assertEqual(self.after(TWO, "take out button"), ["<button>No</button>", '<button id="a">Go</button>'])

    def test_takes_out_every_other_control(self):
        text = '<form action="/x">\n<input name="n"/><select><option>1</select><textarea>t</textarea><a href="/">home</a>\n</form>'
        self.assertEqual(self.labels(text), ["take out a", "take out form", "take out input", "take out select", "take out textarea"])
        self.assertEqual(self.after(text, "take out form"), [""])
        self.assertEqual(self.after(text, "take out input"), [text.replace('<input name="n"/>', "")])
        self.assertEqual(self.after(text, "take out select"), [text.replace("<select><option>1</select>", "")])

    def test_a_button_that_is_never_closed(self):
        self.assertEqual(self.after("<p><button>Go</p>", "take out button"), ["<p>Go</p>"])

    def test_takes_out_disabled(self):
        text = '<button title="now disabled or required" disabled>Go</button>'
        self.assertEqual(self.after(text, "take out disabled"), [text.replace(" disabled>", ">")])
        self.assertEqual(self.after(text, "take out required"), [])

    def test_takes_out_other_attributes(self):
        text = '<input required aria-label="Your > name" aria-live="polite" type="text"><p HIDDEN>x</p>'
        self.assertEqual(self.after(text, "take out required"), [text.replace(" required", "")])
        self.assertEqual(self.after(text, "take out aria-label"), [text.replace(' aria-label="Your > name"', "")])
        self.assertEqual(self.labels(text), ["take out aria-label", "take out hidden", "take out input", "take out required"])
        self.assertEqual(self.after(text, "take out hidden"), [text.replace(" HIDDEN", "")])

    def test_empties_text_with_an_id(self):
        text = '<p>plain</p><p id="total">5 <b>EUR</b></p><p role="alert">Sold</p><p id="none"> </p>'
        self.assertEqual(self.after(text, "empty the text of p"), [text.replace("5 <b>EUR</b>", ""), text.replace("Sold", "")])

    def test_a_whole_page_with_an_id_is_not_one_text(self):
        self.assertEqual(self.labels('<main id="app"><h1>Seats</h1><p id="total">5</p></main>'), ["empty the text of p"])

    def test_takes_out_scripts_and_listeners(self):
        text = "<script>\nconst a = document.querySelector('#a');\na.addEventListener('click', () => { go(')'); });\nstart();\n</script>\n<script src='/x.js'></script>"
        self.assertEqual(self.after(text, "take out script"), [text[text.index("\n<script src"):], text[:text.index("<script src")]])
        self.assertEqual(self.after(text, "take out addEventListener"), [text.replace("a.addEventListener('click', () => { go(')'); })", "void 0")])

    def test_a_comment_is_no_page(self):
        self.assertEqual(self.labels("<!-- <button>Go</button> -->"), [])

    def test_finds_html_in_a_python_string(self):
        text = '"""A page: <button>Go</button>"""\n# <button>\ndef page(name, taken):\n    """<a>x</a>"""\n' \
            '    é = 1\n    return f"""<h1>x</h1>\n<button {\'disabled\' if taken else \'\'} id="b">{name}</button>""" + \'<input \' + \'required>\'\n'
        self.assertEqual(self.labels(text, "app.py"), ["empty the text of button", "take out button", "take out disabled"])
        self.assertEqual(self.after(text, "take out disabled", "app.py"), [text.replace(" {'disabled' if taken else ''}", "")])
        self.assertEqual(self.after(text, "empty the text of button", "app.py"), [text.replace("{name}<", "<")])
        self.assertEqual({c[4] for c in page_strength.changes(text, "app.py", 99)}, {7})

    def test_escaped_quotes(self):
        text = 'PAGE = "<button aria-label=\\"Book a seat\\" id=\\"b\\">Go</button>"\n'
        self.assertEqual(self.after(text, "take out aria-label", "app.py"), [text.replace(' aria-label=\\"Book a seat\\"', "")])

    def test_a_placeholder_stays_and_prints_nothing(self):
        text = 'PAGE = "<button aria-label=\'%(a)s\'>%5.2f %*d 9%%</button>"\n'
        self.assertEqual(self.after(text, "take out button", "app.py"), ['PAGE = "%(a).0s%.0s%.0s%.0s"\n'])
        self.assertEqual(self.after(text, "take out aria-label", "app.py"), ['PAGE = "<button%(a).0s>%5.2f %*d 9%%</button>"\n'])
        self.assertEqual("a%.0s%.0sb" % (5, None), "ab")
        self.assertEqual(self.after(text, "take out button", "app.ts"), ['PAGE = ""\n'])

    def test_an_inline_script_is_changed_like_a_script_file(self):
        code = "\nfunction free(n) {\n  return n > 3;\n}\na.innerHTML = '<button>Go</button>';\na.addEventListener('click', free);\n"
        for rel, text in (("a.html", f"<p>\n</p><script type='module'>{code}</script>"), ("app.py", f'page = """<script>{code}</script>"""\n')):
            at = text.index(code)
            want = [(a + at, b + at, new, said) for a, b, new, said, _ in page_strength.changes(code, "a.js", 99)]
            self.assertEqual([c[:4] for c in page_strength.changes(text, rel, 99) if c[3] != "take out script"], want)
        self.assertEqual(self.labels('<script type="application/json">{"a": "<button>x</button>"}</script>'), ["take out script"])

    def test_a_number_that_names_a_value_is_left_alone(self):
        text = 'PAGE = "<script>function f() {{ return {0} > 1; }}</script>".format(3)\n'
        self.assertNotIn("{1}", "".join(self.after(text, "", "app.py")))
        self.assertTrue(self.after(text, "", "app.py"))

    def test_code_that_builds_a_page(self):
        for rel, text, want in (("a.py", "x = f'<{name}>'\n", True), ("a.py", "x = '<' + name + '>'\n", True), ("a.py", "x = '</p>'\n", True), ("a.ts", "document.createElement('p');\n", True), ("a.ts", "a.innerHTML = b;\n", True),
                                ("a.py", '"""<p>"""\n# <p>\nx = "text/html" if a < b else "a < b"\n', False), ("a.ts", "const a: Map<string, b> = c('text/html');\n", False)):
            with self.subTest(text):
                self.assertEqual(page_strength.builds(text, rel), want)

    def test_elements_that_code_makes(self):
        call = "const p = document.createElement('p'); // createElement\n"
        for rel, text, want in (("a.js", "\n" + call, [2]), ("a.ts", call, [1]), ("a.html", f"<p>createElement\n</p><script>\n{call}</script>", [3]), ("a.py", f"PAGE = '''\n<script>{call}</script>'''\ncreateElement()\n", [2]),
                                ("a.html", f"<script type='text/plain'>{call}</script>", []), ("a.js", "go('createElement')\n", [])):
            with self.subTest(rel + text):
                self.assertEqual(page_strength.made(text, rel, None), (want, []))
        self.assertEqual(page_strength.made(call + "go();\n" + call.replace("p =", "q ="), "a.js", call), ([3], [1]))

    def test_new_lines_come_first(self):
        old = "<button>x</button>\n" * 20
        new, rest = page_strength.split(old[:19 * 5] + "<button>new</button>\n" + old[19 * 5:], "a.html", 12, old)
        self.assertEqual([c[4] for c in new], [6])
        self.assertEqual(len(rest), 11)
        self.assertEqual([len(x) for x in page_strength.split(old, "a.html", 12, None)], [12, 0])
        self.assertEqual([len(x) for x in page_strength.split(old, "a.html", 12, old)], [0, 12])

    def test_finds_html_in_nested_templates(self):
        text = "// <button>\nconst list = (xs: string[]) => `<ul>${xs.map((x) => `<li><button>${x}</button></li>`).join('')}</ul>`;\nconst n: Map<string, number> = m;\n"
        self.assertEqual(self.labels(text, "list.ts"), ["take out button"])
        self.assertEqual(self.after(text, "take out button", "list.ts"), [text.replace("<button>${x}</button>", "")])

    def test_a_script_file(self):
        text = "function free(n) {\n  return n > 3;\n}\nif (ready) document\n  .querySelector('#a')\n  .addEventListener('click', () => free(1));\n"
        self.assertEqual(self.after(text, "take out addEventListener", "app.js"), [text[:text.index("document")] + "void 0;\n"])
        self.assertIn(text.replace("n > 3", "n >= 3"), self.after(text, "", "app.js"))
        self.assertEqual(self.after(text, "", "app.ts"), [])          # the check for TypeScript code tries those

    def test_no_html_gives_nothing(self):
        for rel, text in (("page.html", "just text, 3 < 4"), ("a.py", "A = 'if a < b'\n"), ("a.ts", "const a = 3 > 2;\n"), ("a.js", "go('x')\n"), ("a.py", "def ("), ("a.html", "")):
            with self.subTest(text):
                self.assertEqual(page_strength.changes(text, rel, 12), [])

    def test_limit_spreads_over_the_file(self):
        text = "<button>x</button>\n" * 40
        lines = [c[4] for c in page_strength.changes(text, "page.html", page_strength.PAGE_LIMIT)]
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[0], 1)
        self.assertGreater(lines[-1], 36)
        self.assertEqual(lines, sorted(set(lines)))


class TextTests(unittest.TestCase):
    def test_each_text_is_made_empty(self):
        code = "'''Doc.'''\nA = 'a' + f'b{A}'\nB = b'c'\nC = ''\n"
        self.assertEqual([(code[a:b], new, line) for a, b, new, _, line in page_strength.texts(code, "a.py")], [("'a'", '""', 2), ("f'b{A}'", '""', 2), ("b'c'", 'b""', 3)])
        code = "import { x } from './x.ts';\nimport './y.ts';\nconst z = await import('./z.ts');\nexport const s = `a${x}` + 'b';\n"
        self.assertEqual([code[a:b] for a, b, *_ in page_strength.texts(code, "a.ts")], ["`a${x}`", "'b'"])


if __name__ == "__main__":
    unittest.main()
