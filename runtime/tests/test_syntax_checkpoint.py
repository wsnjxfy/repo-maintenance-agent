"""A syntax fallback needs matching compiler, import, test and submission evidence."""
import unittest

from runtime.tests import test_variant_checkpoint as fixtures


class SyntaxCheckpoint(unittest.TestCase):
    setUp = fixtures.Variants.setUp
    send = fixtures.Variants.send
    export_patch = fixtures.Variants.export_patch
    pick = fixtures.Variants.pick
    is_protected = fixtures.Variants.is_protected

    def is_readable(self, name):
        return name == "core.py"

    def prepare(self):
        self.guard.syntax_checkpoint = True
        self.send("good", (fixtures.PRIMARY,))
        review = dict(truncated=False, findings=[dict(kind="syntax", line=4, detail="invalid syntax")])
        self.guard.observe_edit(["core.py"], {"core.py": review}, {"core.py": "bad"})

    def invalid(self, **kw):
        stderr = 'E     File "D:\\work\\core.py", line 4\nE       f(\nE        ^\nE   SyntaxError: invalid syntax\n'
        args = dict(status="error", returncode=4, junit_case_records=0, collected=None, stderr=stderr, passed=0)
        self.send("bad", (fixtures.PRIMARY,), **dict(args, **kw))

    def test_select_and_audit(self):
        self.prepare()
        self.invalid()
        self.assertEqual(self.pick(), b"good")
        self.assertEqual(self.guard.audit["reason"], "syntax_error")
        self.assertEqual((self.root/"rejected.patch").read_bytes(), b"bad")

    def test_require_exact_confirmation(self):
        self.prepare()
        for update in (dict(timed_out=True), dict(status="failed"), dict(timeout_seconds=2),
                       dict(junit_case_records=1), dict(collected=1), dict(skipped=1), dict(returncode=0),
                       dict(stderr='File "core.py", line 40\nSyntaxError: invalid syntax'),
                       dict(stderr='File "othercore.py", line 4\nSyntaxError: invalid syntax'),
                       dict(stderr='File "core.py", line 4\nSyntaxError: unexpected EOF'),
                       dict(command=["pytest", "--junitxml=x", fixtures.EXTRA])):
            self.invalid(**update)
            self.assertEqual(self.pick(), b"bad")

    def test_disabled_missing_or_stale(self):
        self.invalid()
        self.assertEqual(self.pick(), b"bad")
        self.prepare()
        self.guard.syntax_checkpoint = False
        self.invalid()
        self.assertEqual(self.pick(), b"bad")
        self.guard.syntax_checkpoint = True
        self.invalid()
        self.assertEqual(self.pick(workspace_digest="changed"), b"bad")
        self.assertEqual(self.pick(protected_violations=["t"]), b"bad")
        self.guard.observe_edit(["core.py"], {}, {})
        self.invalid()
        self.assertEqual(self.pick(), b"bad")

    def test_mismatch_and_protected(self):
        self.prepare()
        self.guard.syntax_issues["core.py"] = ("older", 4, "invalid syntax")
        self.invalid()
        self.assertEqual(self.pick(), b"bad")
        self.guard.syntax_issues["core.py"] = ("bad", 4, "invalid syntax")
        self.is_protected = lambda path: True
        self.invalid()
        self.assertEqual(self.pick(), b"bad")
        self.is_protected = lambda path: False
        self.is_readable = lambda path: False
        self.invalid()
        self.assertEqual(self.pick(), b"bad")
