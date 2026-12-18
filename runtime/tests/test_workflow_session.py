"""Offline unit tests for Session's opt-in workflow observations."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from runtime.local import LocalEnvironment
from runtime.session import Session
from tools.specs import TOOL_SPECS


DIFF = """\
diff --git a/pkg/app.py b/pkg/app.py
--- a/pkg/app.py
+++ b/pkg/app.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 4
diff --git a/pkg/other.py b/pkg/other.py
--- a/pkg/other.py
+++ b/pkg/other.py
@@ -1 +1 @@
-LIMIT = 2
+LIMIT = 5
"""


class WorkflowSessionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hj10-workflow-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        (self.workspace / "pkg").mkdir(parents=True)
        (self.workspace / "pkg" / "app.py").write_bytes(b"VALUE = 1\n")
        (self.workspace / "pkg" / "other.py").write_bytes(b"LIMIT = 2\n")
        (self.workspace / "tests").mkdir()
        (self.workspace / "tests" / "test_app.py").write_bytes(b"def test_app(): pass\n")
        self.env = LocalEnvironment(self.workspace, scratch=self.root / "scratch")
        self.protocol = {"max_actions": 4, "wall_time_seconds": 30, "test_timeout_seconds": 12.5}

    def make_session(self, **options):
        return Session(self.env, self.root / "controller", self.protocol,
                       TOOL_SPECS, TOOL_SPECS, **options)

    def test_decorator_observation_switch_and_fix_in_counted_edits(self):
        for enabled, path in ((False, "pkg/app.py"), (True, "pkg/other.py")):
            self.protocol["phased_features"] = {"decorator_names": enabled}
            session = self.make_session(track_source_edits=True)
            session.activate()
            result = session.dispatch("edit_lines", dict(path=path, start=1, end=1,
                                      new="@register(Item)\ndef f(): pass"))
            issues = result["python_review"][path]["findings"]
            self.assertEqual([x["detail"] for x in issues], ["Item"] if enabled else [])
            result = session.dispatch("replace_text", dict(path=path, old="@register",
                                      new="from lib import Item\n@register"))
            self.assertFalse(result["python_review"][path]["findings"])
            self.assertEqual(session.workflow_budget()["remaining_actions"], 2)

    def check_edit(self, session, tool, args, changed):
        result = session.dispatch(tool, args)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source_changes"], changed)

    def test_reports_remaining_action_wall_time_and_test_timeout(self):
        session = self.make_session()
        with patch("runtime.session.time.monotonic", return_value=100.0) as clock:
            session.activate()
            self.assertEqual(session.workflow_budget(),
                             {"remaining_actions": 4, "remaining_seconds": 30.0, "test_timeout": 12.5})
            clock.return_value = 107.25
            session.dispatch("read_lines", {"path": "pkg/app.py"})
            self.assertEqual(session.workflow_budget(),
                             {"remaining_actions": 3, "remaining_seconds": 22.75, "test_timeout": 12.5})
            clock.return_value = 140.0
            self.assertEqual(session.workflow_budget()["remaining_seconds"], 0.0)

    def test_rejects_protected_and_unsafe_paths(self):
        session = self.make_session(track_source_edits=True)
        self.assertTrue(session.is_editable_path("pkg/./app.py"))
        self.assertFalse(session.is_editable_path("tests/./test_app.py"))
        for path in ("tests/test_app.py", "pkg/../app.py", ".git/config", ".pytest_cache/value",
                     str(self.workspace / "pkg" / "app.py")):
            with self.subTest(path=path):
                self.assertFalse(session.is_editable_path(path))
        session.activate()
        for path in ("tests/test_new.py", "../outside.py"):
            with self.subTest(path=path):
                result = session.dispatch("create_file", {"path": path, "content": "VALUE = 1\n"})
                self.assertFalse(result["ok"], result)
                self.assertNotIn("source_changes", result)
                self.assertFalse((self.workspace / path).exists())

    def test_tracks_content_changes_and_ignores_successful_noop(self):
        session = self.make_session(track_source_edits=True)
        session.activate()
        self.check_edit(session, "replace_text", {"path": "pkg/./app.py", "old": "1", "new": "3"},
                        ["pkg/app.py"])
        self.check_edit(session, "edit_lines", {"path": "pkg/app.py", "start": 1, "end": 1,
                                                "new": "VALUE = 3"}, [])
        self.check_edit(session, "edit_lines", {"path": "pkg/app.py", "start": 1, "end": 1,
                                                "new": "VALUE = 5"}, ["pkg/app.py"])

    def test_tracks_all_patch_targets_and_creation_and_reversion(self):
        subprocess.run(["git", "init", "-q"], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "config", "core.autocrlf", "false"], cwd=self.workspace,
                       check=True, capture_output=True)
        session = self.make_session(track_source_edits=True)
        session.activate()
        self.check_edit(session, "apply_patch", {"patch": DIFF}, ["pkg/app.py", "pkg/other.py"])
        self.check_edit(session, "create_file", {"path": "pkg/new.py", "content": ""}, ["pkg/new.py"])
        self.check_edit(session, "revert_file", {"path": "pkg/new.py"}, ["pkg/new.py"])
        self.assertFalse((self.workspace / "pkg" / "new.py").exists())
        self.assertEqual((self.workspace / "pkg" / "other.py").read_bytes(), b"LIMIT = 5\n")

    def test_visible_test_side_effects_are_not_counted_as_edit_actions(self):
        session = self.make_session(track_source_edits=True)
        session.activate()

        def run_visible_tests(command, *, timeout, logs):
            cache = self.workspace / ".pytest_cache"
            cache.mkdir()
            (cache / "test_cache").write_bytes(b"cached test results")
            (self.workspace / "pkg" / "generated.py").write_bytes(b"VALUE = 6\n")
            junit = Path(command[-2].split("=", 1)[1])
            junit.write_bytes(b"<testsuite><testcase name='test_app'/></testsuite>")
            return {"stdout": "collected 1 item", "returncode": 0, "timed_out": False}

        with patch.object(self.env, "run", side_effect=run_visible_tests):
            result = session.dispatch("run_visible_tests", {"paths": ["tests/test_app.py"]})
            self.assertEqual(result["result"]["status"], "passed")
            self.assertNotIn("source_changes", result)
        self.check_edit(session, "edit_lines", {"path": "pkg/app.py", "start": 1, "end": 1,
                                                "new": "VALUE = 1"}, [])

    def test_default_preserves_legacy_edit_observations(self):
        session = self.make_session()
        session.activate()
        result = session.dispatch("replace_text", {"path": "pkg/app.py", "old": "1", "new": "3"})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["changed_paths"], ["pkg/app.py"])
        self.assertNotIn("source_changes", result)
        self.assertNotIn("python_review", result)

    def test_python_review_is_part_of_edit_and_tracks_original_revision(self):
        session = self.make_session(track_source_edits=True)
        session.activate()
        def edit(old, new):
            event = session.dispatch("replace_text", {"path":"pkg/app.py", "old":old, "new":new})
            return event["python_review"]["pkg/app.py"]["findings"]
        self.assertEqual(edit("1", "inspect.cleandoc('a')")[0]["detail"], "inspect")
        self.assertEqual(edit("'a'", "'b'")[0]["detail"], "inspect")
        self.assertEqual(edit("VALUE =", "import inspect\nVALUE ="), [])
        self.assertEqual(session.state["action_count"], 3)
