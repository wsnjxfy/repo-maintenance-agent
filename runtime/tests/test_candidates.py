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
    def test_partial_checkpoint_requires_a_changed_crash_in_the_repair(self):
        def failure(kind, extra=""):
            message = kind + ": bad value"
            data = result(("tests.test_issue.test_case[right]", message))
            data["stdout"] = ("=== FAILURES ===\n___ test_case[right] ___\n"
                              "tests/test_issue.py:8: in test_case\n    run()\n"
                              "caller.py:9: in run\n    convert()\n"
                              + extra + "E   " + message + "\n=== summary ===")
            return data

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            current = {}

            class Env:
                def export_patch(self, path):
                    path.write_bytes(current["core.py"].encode())

                def is_protected(self, name):
                    return False

            guard = CandidateGuard(root/"checkpoints", TARGET, partial_guard=True)
            def observe(event, source, data):
                current.update({"core.py":source})
                guard.observe(Env(), {"core.py":"original"}, current, data, event)

            first = failure("AttributeError")
            first.update(failed=2, passed=0)
            first["failure_cases"].append(dict(name="left", diagnostic=dict(complete=True, body="assert mismatch")))
            observe(1, "original", first)
            better = failure("AttributeError")
            observe(2, "partial", better)
            self.assertEqual(guard.best["partial"]["fixed"], ["left"])
            frame = "core.py:35: in convert\n    invalid()\n"
            bad = failure("ValueError", frame)
            for other in (failure("ValueError"), failure("AttributeError", frame),
                          failure("ValueError", frame.replace("core.py", "other.py")),
                          dict(bad, timeout_seconds=59), dict(bad, skipped=1),
                          dict(bad, case_set_sha256="changed")):
                observe(3, "different", other)
                self.assertIsNone(guard.regressed)
            observe(4, "bad", bad)
            self.assertEqual(guard.regressed["outcome"], "partial_exception")
            patch_file = root/"final.patch"
            Env().export_patch(patch_file)
            raw = dict(patch_sha256=sha256(b"bad").hexdigest(), protected_violations=[],
                       workspace_digest=digest(current))
            guard.select(patch_file, dict(raw, workspace_digest="subsequent edit"))
            self.assertEqual(patch_file.read_bytes(), b"bad")
            guard.select(patch_file, raw)
            self.assertEqual(raw["candidate_selection"]["reason"], "partial_exception")
            self.assertEqual(raw["visible_tests"], better)
            self.assertEqual(patch_file.read_bytes(), b"partial")
            self.assertEqual((root/"checkpoints/rejected.patch").read_bytes(), b"bad")
            observe(5, "solved", result())
            self.assertEqual(guard.best["patch"], b"solved")
            self.assertIsNone(guard.regressed)

            # With partial protection off, changing one exception into another
            # has no ordering in the original severity-only comparison.
            guard = CandidateGuard(root/"disabled", TARGET, partial_guard=False)
            observe(1, "original", first)
            observe(2, "partial", better)
            observe(3, "bad", bad)
            self.assertEqual(guard.audit["checks"][-1]["outcome"], "no_dominance")
            Env().export_patch(patch_file)
            candidate = dict(patch_sha256=sha256(b"bad").hexdigest(), protected_violations=[],
                             workspace_digest=digest(current))
            guard.select(patch_file, candidate)
            self.assertEqual(candidate["candidate_selection"]["selected"], "current")
            self.assertEqual(patch_file.read_bytes(), b"bad")
            self.assertFalse((root/"disabled/rejected.patch").exists())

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
