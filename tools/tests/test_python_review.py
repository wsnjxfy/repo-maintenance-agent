"""Incremental static review is conservative about uncertain Python bindings."""
import unittest

from tools.python_review import review


class ReviewTests(unittest.TestCase):
    def test_only_new_unresolved_names_and_shift(self):
        source = b"existing.open()\ndef clean(x):\n    return x\n"
        changed = source.replace(b"return x", b"return inspect.cleandoc(x)")
        issue = review(source, source, changed)
        self.assertEqual(issue["findings"], [dict(kind="unbound_attribute_root", detail="inspect", line=3)])
        self.assertEqual((issue["start"], issue["end"], issue["delta"]), (3, 3, 0))
        fixed = review(source, changed, b"import inspect\n" + changed)
        self.assertEqual(fixed["findings"], [])
        self.assertEqual((fixed["start"], fixed["end"], fixed["delta"]), (1, 0, 1))

    def test_bindings_and_dynamic_cases(self):
        for source in ("import os as mod\nmod.name", "from os import path as mod\nmod.join()",
                       "def f(mod): return mod.value", "def f():\n mod = 0\n return mod.real",
                       "def f(mod):\n def inner(): return mod.name\n return inner",
                       "def f(): return mod.value\nimport mod", "if flag: import mod\nmod.value",
                       "from somewhere import *\nmod.value", "globals()['mod'] = obj\nmod.value",
                       "str.upper('abc')", "class C:\n def get(self): return self.value"):
            with self.subTest(source=source):
                self.assertEqual(review(b"", b"", source.encode())["findings"], [])

    def test_syntax_and_unknown_encoding(self):
        self.assertEqual(review(b"", b"", b"return 1")["findings"][0]["kind"], "syntax")
        self.assertEqual(review(b"", b"", b"\xff")["skipped"], "unsupported_source")
