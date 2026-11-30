#!/usr/bin/env python3
"""Check the actual Julia/IPython display bridge (requires the course environment)."""

import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from IPython.core.interactiveshell import InteractiveShell


class JuliaMagicChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shell = InteractiveShell.instance()
        bridge = Path(__file__).resolve().parents[1] / "binder" / "10-julia-magic.py"
        cls.bridge = runpy.run_path(str(bridge))
        cls.bridge["_ensure_julia"]()

    def execute(self, code):
        with patch.object(self.shell.display_pub, "publish") as publish:
            self.assertIsNone(self.bridge["julia"]("", code))
        return [call.kwargs["data"] for call in publish.call_args_list]

    def test_final_values(self):
        for code, expected in [("1 + 2", "3"), ("x_magic = 7", "7"),
                               ('"a; # not a comment"', '"a; # not a comment"')]:
            with self.subTest(code=code):
                self.assertEqual(self.execute(code), [{"text/plain": expected}])
        matrix = self.execute("[1//2 2//3]")[0]["text/plain"]
        self.assertIn("1//2", matrix)
        self.assertIn("2//3", matrix)

    def test_latex_return_values(self):
        for expression in ('l_show(L"U = ", [1//2 2//3])',
                           'LAlatex.l_show(L"U = ", [1//2 2//3])',
                           'L"x^2"'):
            with self.subTest(expression=expression):
                outputs = self.execute(expression)
                self.assertEqual(len(outputs), 1)
                self.assertIn("text/latex", outputs[0])
        self.assertIn(r"\frac", self.execute('l_show([1//2;;])')[0]["text/latex"])

    def test_semicolon_and_nothing(self):
        for code in ("1 + 2;", "1 + 2; # trailing comment", "1 + 2; #= comment =#",
                     "nothing", "# comment only", ""):
            with self.subTest(code=code):
                self.assertEqual(self.execute(code), [])

    def test_explicit_displays(self):
        self.assertEqual(self.execute("display(1)"), [{"text/plain": "1"}])
        self.assertEqual(self.execute("display(1); 2"),
                         [{"text/plain": "1"}, {"text/plain": "2"}])
        self.assertEqual(self.execute("display(1); 2;"), [{"text/plain": "1"}])
        outputs = self.execute('display(l_show(L"x = ", 2))')
        self.assertEqual(len(outputs), 1)
        self.assertIn("text/latex", outputs[0])
        self.assertIn("text/latex", self.execute('Base.display(L"x");')[0])
        self.assertEqual(self.execute('display(MIME("text/html"), HTML("<b>x</b>"))'),
                         [{"text/html": "<b>x</b>"}])

    def test_rich_mime_types(self):
        self.assertEqual(self.execute('HTML("<b>hello</b>")')[0]["text/html"],
                         "<b>hello</b>")
        self.execute('''
        struct MagicSVG end
        Base.show(io::IO, ::MIME"image/svg+xml", ::MagicSVG) = print(io, "<svg/>")
        struct MagicPNG end
        Base.show(io::IO, ::MIME"image/png", ::MagicPNG) = write(io, UInt8[0x89, 0x50])
        nothing
        ''')
        self.assertEqual(self.execute("MagicSVG()")[0]["image/svg+xml"], "<svg/>")
        self.assertEqual(self.execute("MagicPNG()")[0]["image/png"], "iVA=")

    def test_source_is_not_rewritten(self):
        self.assertEqual(self.execute('"l_show(x) display(y)"'),
                         [{"text/plain": '"l_show(x) display(y)"'}])
        self.execute("using LAlatex\nmagic_sum = 0\nfor i in 1:3\nmagic_sum += i\nend")
        self.assertEqual(self.execute("magic_sum"), [{"text/plain": "6"}])

    def test_errors_propagate(self):
        with self.assertRaises(Exception):
            self.execute('error("magic regression test")')
        self.assertEqual(self.execute("2 + 3"), [{"text/plain": "5"}])

    def test_python_helper_still_displays(self):
        with patch.object(self.shell.display_pub, "publish") as publish:
            result = self.bridge["l_show"]("x = ", 2)
        self.assertIsNone(result)
        self.assertEqual(publish.call_count, 1)
        self.assertIn("text/latex", publish.call_args.kwargs["data"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
