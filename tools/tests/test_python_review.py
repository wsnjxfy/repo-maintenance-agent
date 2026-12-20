"""Incremental static review is conservative about uncertain Python bindings."""
import unittest

from tools.python_review import review


class ReviewTests(unittest.TestCase):
    decorated = b"@register(Item, str, tag=Item)\ndef visit(obj): pass\n"

    def test_new_direct_decorator_binding_and_fix(self):
        source = b"from hooks import register\n"
        added = source + self.decorated
        issue = dict(kind="unbound_decorator_argument", detail="Item", line=2)
        self.assertEqual(review(source, source, added)["findings"], [issue])
        self.assertFalse(review(source, source, added, decorator_names=False)["findings"])
        self.assertFalse(review(source, added, b"from api import Item\n"+added)["findings"])
        self.assertFalse(review(added, added, b"# moved\n"+added)["findings"])

    def test_aliases_dynamic_and_conditional_bindings(self):
        for prefix in (b"from api import Entry as Item", b"import api as Item", b"from api import *",
                       b"class Item: pass", b"if flag: Item = factory()", b"globals()['Item'] = obj",
                       b"exec(config)", b"vars().update(config)", b"Item = object"):
            with self.subTest(prefix=prefix):
                self.assertFalse(review(b"", b"", prefix+b"\n"+self.decorated)["findings"])

    def test_local_and_indirect_names_are_out_of_scope(self):
        for source in (b"def outer():\n @register(Item)\n def child(): pass",
                       b"class Group:\n @register(Item)\n def child(): pass",
                       b"@register(nested(Item), *args, **kw)\nclass Group: pass"):
            self.assertFalse(review(b"", b"", source)["findings"])

    def test_incomplete_or_uncertain_snapshot(self):
        for baseline in (b"@register(", b"from package import *", b"exec(expr)"):
            self.assertFalse(review(baseline, baseline, self.decorated)["findings"])
        self.assertEqual([f["kind"] for f in review(b"", b"", b"@register(Item)\n")["findings"]], ["syntax"])

    def test_keyword_async_class_and_issue_limit(self):
        code = b"@f(item=Other)\nasync def g(): pass\n@f(A,B,C,D)\nclass K: pass"
        result = review(b"", b"", code)
        self.assertEqual([f["detail"] for f in result["findings"]], ["Other", "A", "B", "C"])
        self.assertTrue(result["truncated"])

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
