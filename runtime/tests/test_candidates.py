"""Comparable evidence and freeze semantics for public candidates."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runtime.candidates import CandidateGuard, public_result, worse
from runtime.fsguard import digest
from runtime.local import LocalEnvironment
from runtime.session import Session
from tools.specs import TOOL_SPECS


TARGET = "tests/test_issue.py::test_case"


def result(*failures):
    cases = [dict(name=name, diagnostic=dict(complete=True, exception=error, body="assert mismatch"))
             for name, error in failures]
    return dict(command=["pytest", "--junitxml=x", TARGET], timeout_seconds=60, case_set_sha256="cases",
                status="failed" if cases else "passed", returncode=int(bool(cases)), collected=2,
                junit_case_records=2, passed=2-len(cases), failed=len(cases), failure_cases=cases)


class GuardTests(unittest.TestCase):
    def test_loss_of_same_exit_diagnostic_retains_latest_nonmasking_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = CandidateGuard(root/"checkpoints", TARGET, warning_guard=True)
            current = {}

            class Env:
                def export_patch(self, path):
                    path.write_bytes(current["src"].encode())

                def is_protected(self, name):
                    return False

            def observe(event, source, warnings):
                current.update(src=source)
                test = result(("a", None))
                case, = test["failure_cases"]
                case["diagnostic"].update(warnings=warnings, body=" ".join(warnings+["assert 1 == 0"]))
                guard.observe(Env(), {"src":"original"}, current, test, event)

            observe(1, "original", ["doc.py:1: WARNING: unknown page home"])
            observe(2, "edited", ["doc.py:5: WARNING: unknown page home"])
            observe(3, "masked", [])
            patch = root/"final.patch"
            Env().export_patch(patch)
            raw = dict(patch_sha256=sha256(b"masked").hexdigest(), protected_violations=[],
                       workspace_digest=digest(current))
            guard.select(patch, raw)
            self.assertEqual(patch.read_bytes(), b"edited")
            self.assertEqual(raw["candidate_selection"]["reason"], "warning_lost")
            self.assertEqual(raw["candidate_selection"]["selected_event"], 2)
            self.assertEqual((root/"checkpoints/rejected.patch").read_bytes(), b"masked")

    def test_explicit_finish_uses_the_same_checkpoint_as_finalize(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            work = root/"workspace"
            work.mkdir()
            source = work/"source.py"
            source.write_bytes(b"old")
            env = LocalEnvironment(work, scratch=root/"scratch")
            session = Session(env, root/"controller", {}, TOOL_SPECS, TOOL_SPECS)
            session.protect_candidate(TARGET)
            session.activate()
            def export(path):
                path.write_bytes(source.read_bytes())
            with patch.object(env, "export_patch", side_effect=export):
                for content, error in ((b"old", None), (b"new", "TypeError: new crash")):
                    source.write_bytes(content)
                    observed = dict(ok=True, result=result(("a", error)))
                    with patch("runtime.session.handlers.dispatch", return_value=observed):
                        session.dispatch("run_visible_tests", dict(paths=[TARGET]))
                response = session.dispatch("finish", dict(reason="freeze"))
                submitted = response["result"]["submission"]
                self.assertEqual(submitted["candidate_selection"]["selected"], "checkpoint")
                self.assertEqual(Path(submitted["patch"]).read_bytes(), b"old")
                self.assertEqual(source.read_bytes(), b"new")
                self.assertEqual(session.state["action_count"], 2)

    def test_strict_regression_does_not_trade_off_cases(self):
        old = {"a": 1, "b": 1}
        self.assertTrue(worse({"a": 2, "b": 1}, old))
        self.assertFalse(worse({"a": 2}, old))
        self.assertFalse(worse(old, old))
        self.assertFalse(worse({}, old))
        self.assertTrue(worse({"a": 1}, {}))

    def test_unreliable_failure_cannot_select_candidate(self):
        test = result(("a", None))
        for change in (dict(timed_out=True), dict(errors=1), dict(skipped=1), dict(case_set_sha256=None),
                       dict(failure_cases=[]), dict(collected=1), dict(command=["pytest", TARGET])):
            self.assertIsNone(public_result({**test, **change}))
        test["failure_cases"][0]["diagnostic"]["complete"] = False
        self.assertIsNone(public_result(test))

    def test_prefer_prior_nonempty_patch_and_keep_raw(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            guard = CandidateGuard(root/"checkpoints", TARGET)
            current = {}
            class Env:
                def export_patch(self, path):
                    path.write_bytes(current["src"].encode())

                def is_protected(self, name):
                    return name == "tests"
            initial = dict(src="baseline")
            def record(source, observed, event):
                current.update(src=source)
                guard.observe(Env(), initial, current, observed, event)
            first = result(("a", None), ("b", None))
            better = result(("a", None))
            crash = result(("a", "AttributeError: missing"))
            record("baseline", first, 1)
            record("better", better, 2)
            for change in (dict(timeout_seconds=30), dict(case_set_sha256="different"),
                           dict(command=["pytest", "--junitxml=x", "other"])):
                record("untested", {**crash, **change}, 3)
                self.assertIsNone(guard.regressed)
            record("bad", crash, 4)
            patch = root/"final.patch"
            Env().export_patch(patch)
            raw = dict(patch_sha256=sha256(b"bad").hexdigest(), protected_violations=[],
                       workspace_digest=digest(current))
            guard.select(patch, dict(raw, workspace_digest="new revision"))
            guard.select(patch, dict(raw, protected_violations=["tests"]))
            self.assertEqual(patch.read_bytes(), b"bad")
            guard.select(patch, raw)
            self.assertEqual(patch.read_bytes(), b"better")
            self.assertEqual(raw["patch_sha256"], sha256(b"better").hexdigest())
            self.assertEqual(raw["visible_tests"], better)
            self.assertEqual(raw["changes"], ["src"])
            self.assertEqual(raw["candidate_selection"]["selected_event"], 2)
            self.assertEqual((root/"checkpoints/rejected.patch").read_bytes(), b"bad")
