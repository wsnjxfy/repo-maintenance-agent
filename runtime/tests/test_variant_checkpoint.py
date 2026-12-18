"""A public checkpoint must survive three comparable, confirmed test groups."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from runtime.candidates import CandidateGuard
from runtime.fsguard import digest

PRIMARY = "tests/test_first.py::test_case"
EXTRA = "tests/test_extra.py::test_examples"
REG = ("tests/test_old.py", "tests/test_more.py")


def observed(paths, failed, **updates):
    return dict(dict(command=["pytest", "--junitxml=x", *paths], timeout_seconds=60,
                     status="failed" if failed else "passed", returncode=int(bool(failed)),
                     case_set_sha256=paths[0], passed=18-failed, failed=failed,
                     junit_case_records=18, collected=18, failure_cases=[]), **updates)


class Variants(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.guard = CandidateGuard(self.root, PRIMARY, variant_target=EXTRA, regression_targets=REG)
        self.event = 0

    def export_patch(self, path):
        path.write_bytes(self.current["core.py"].encode())

    def is_protected(self, name):
        return False

    def test_group(self):
        self.series("first", 4)
        self.series("last", 8)
        self.assertEqual(self.pick(), b"first")
        self.assertEqual(self.guard.audit["reason"], "variant_regression")
        self.assertEqual((self.root/"rejected.patch").read_bytes(), b"last")

    def send(self, body, paths, failed=0, **updates):
        self.event += 1
        self.current = {"core.py": body}
        self.guard.observe(self, {"core.py": "base"}, self.current, observed(paths, failed, **updates), self.event)

    def series(self, body, failed, **updates):
        self.send(body, (PRIMARY,))
        self.send(body, (EXTRA,), failed, **updates)
        self.send(body, REG)

    def pick(self, **updates):
        path = self.root/"final.patch"
        self.export_patch(path)
        result = dict(patch_sha256=sha256(path.read_bytes()).hexdigest(), protected_violations=[],
                      workspace_digest=digest(self.current))
        self.guard.select(path, dict(result, **updates))
        return path.read_bytes()

    def test_identity_and_counts(self):
        self.series("first", 4)
        for kwargs in (dict(timeout_seconds=90), dict(case_set_sha256="changed"), dict(skipped=1),
                       dict(timed_out=True), dict(errors=2), dict(passed=1), dict(collected=0),
                       dict(returncode=0), dict(command=["pytest", "--junitxml=x", PRIMARY])):
            self.series("last", 8, **kwargs)
            self.assertEqual(self.pick(), b"last")

    def test_same_revision_and_no_new_changes(self):
        self.series("first", 4)
        self.send("last", (PRIMARY,))
        self.send("new", (EXTRA,), 8)
        self.send("new", REG)
        self.assertEqual(self.pick(), b"new")
        self.series("last", 8)
        self.assertEqual(self.pick(workspace_digest="unseen"), b"last")
        self.assertEqual(self.pick(protected_violations=["test"]), b"last")

    def test_no_loss_no_swap(self):
        self.series("first", 4)
        self.series("last", 4)
        self.assertEqual(self.pick(), b"last")
        self.series("better", 0)
        self.assertEqual(self.pick(), b"better")
        self.assertEqual(self.guard.challenge_best["patch"], b"better")

    def test_missing_or_different_regression_does_not_confirm(self):
        self.series("first", 4)
        for paths, failed in ((REG, 2), (REG[:1], 0), (REG[::-1], 0)):
            self.send("last", (PRIMARY,))
            self.send("last", (EXTRA,), 8)
            self.send("last", paths, failed)
            self.assertEqual(self.pick(), b"last")
        self.send("last", (PRIMARY,))
        self.send("last", (EXTRA,), 8)
        self.guard.invalidate_test()
        self.send("last", REG)
        self.assertEqual(self.pick(), b"last")
