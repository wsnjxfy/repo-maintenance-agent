"""Verify visible-test isolation with a fresh Python child in each disposable copy."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from runtime.local import LocalEnvironment
from runtime.session import Session
from tools.specs import TOOL_SPECS


PYTEST_ENTRYPOINT = """\
from pathlib import Path
import runpy
import sys

filename, testcase = sys.argv[-1].split("::")
runpy.run_path(filename)[testcase]()
junit = next(arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--junitxml="))
Path(junit).write_text("<testsuite><testcase name='test_write_cache'/></testsuite>", encoding="utf-8")
print("collected 1 item")
"""
CACHE_TEST = """\
from pathlib import Path
import fixture_source

def test_write_cache():
    workspace = Path.cwd().resolve()
    assert Path(fixture_source.__file__).resolve() == workspace / "src" / "fixture_source.py"
    for name in (".git", ".env", "control-only"):
        assert not (workspace / name).exists(), name
    cache = workspace / "pylint" / "pylint" / "Cache"
    assert not cache.exists()
    cache.mkdir(parents=True)
    (cache / "run.stats").write_bytes(b"\\x80\\xff\\x00")
    (cache / "marker.temp").touch()
    (cache / "pylint-crash.log").write_text("synthetic crash log", encoding="utf-8")
    print("workspace=" + str(workspace))
    print("value=" + str(fixture_source.VALUE))
"""


class VisibleTestIsolationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hj10-vis-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "workspace"
        for directory in ("src", "tests", "control-only"):
            (self.workspace / directory).mkdir(parents=True)
        for name, body in (
            ("src/fixture_source.py", "VALUE = 1\n"),
            ("tests/test_visible.py", CACHE_TEST),
            ("pytest.py", PYTEST_ENTRYPOINT),
            (".env", "SYNTHETIC_SENTINEL=not-a-credential"),
            ("control-only/fixture", "synthetic control material"),
        ):
            (self.workspace / name).write_bytes(body.encode("utf-8"))
        for args in (
            ["init", "-q"],
            ["config", "core.autocrlf", "false"],
            ["add", "-A"],
            ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "-qm", "fixture"],
        ):
            subprocess.run(["git", *args], cwd=self.workspace, check=True, capture_output=True)
        self.env = LocalEnvironment(self.workspace, scratch=self.root / "scratch",
                                    source_dir="src", isolate_visible_tests=True)
        self.session = Session(self.env, self.root / "controller",
                               {"test_timeout_seconds": 20, "wall_time_seconds": 90},
                               TOOL_SPECS, TOOL_SPECS, track_source_edits=True)
        self.session.activate()
        self.selector = {"paths": ["tests/test_visible.py::test_write_cache"], "timeout_seconds": 12}

    def run_cache_test(self, value):
        observation = self.session.dispatch("run_visible_tests", self.selector)
        self.assertTrue(observation["ok"], observation)
        self.assertNotIn("source_changes", observation)
        result = observation["result"]
        self.assertEqual(result["status"], "passed", result)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["isolation"], "disposable_workspace")
        self.assertEqual(result["timeout_seconds"], 12)
        self.assertGreater(result["test_process_timeout_seconds"], 0)
        self.assertLessEqual(result["test_process_timeout_seconds"], 12)
        self.assertIn(f"value={value}", result["stdout"])
        workspace, = (Path(line.removeprefix("workspace=")) for line in result["stdout"].splitlines()
                      if line.startswith("workspace="))
        self.assertTrue(workspace.is_relative_to(self.env.scratch))
        self.assertFalse(workspace.exists())
        self.assertTrue(Path(result["junit"]).is_file())
        self.assertTrue(Path(result["log"]).is_file())
        self.assertFalse((self.workspace / "pylint").exists())
        return workspace

    def test_new_copy_preserves_source_provenance_and_frozen_patch(self):
        first = self.run_cache_test(1)
        second = self.run_cache_test(1)
        self.assertNotEqual(first, second)
        empty = self.root / "empty.patch"
        self.env.export_patch(empty)
        self.assertEqual(empty.read_bytes(), b"")

        edited = self.session.dispatch("replace_text", {"path": "src/fixture_source.py",
                                                       "old": "VALUE = 1", "new": "VALUE = 2"})
        self.assertEqual(edited["source_changes"], ["src/fixture_source.py"])
        self.run_cache_test(2)
        result = self.session.finalize()
        self.assertEqual(result["changes"], ["src/fixture_source.py"])
        self.assertEqual(result["protected_violations"], [])
        content = Path(result["patch"]).read_bytes()
        self.assertIn(b"+VALUE = 2", content)
        self.assertNotIn(b"pylint/pylint/Cache", content)

    def test_copy_and_test_share_the_session_deadline(self):
        view = self.env.for_visible_tests(self.session.deadline)
        copy_method = type(view)._copy

        def copy_with_elapsed_time(view, destination, deadline):
            self.assertEqual(deadline, 108)
            copy_method(view, destination, deadline)
            clock.return_value = 104.0

        self.session.deadline = 108.0
        with (
            patch("runtime.local.time.monotonic", return_value=100.0) as clock,
            patch.object(type(view), "_copy", autospec=True, side_effect=copy_with_elapsed_time),
        ):
            observation = self.session.dispatch("run_visible_tests", self.selector)
        result = observation["result"]
        self.assertEqual(result["status"], "passed", result)
        self.assertEqual(result["timeout_seconds"], 12)
        self.assertEqual(result["test_process_timeout_seconds"], 4.0)
        self.assertEqual(result["elapsed_seconds"], 4.0)

    def test_copy_timeout_does_not_start_test_process(self):
        view = self.env.for_visible_tests(self.session.deadline)
        with (
            patch.object(type(view), "_copy", side_effect=TimeoutError("synthetic copy timeout")),
            patch.object(LocalEnvironment, "run") as launch,
        ):
            observation = self.session.dispatch("run_visible_tests", self.selector)
        launch.assert_not_called()
        result = observation["result"]
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["timeout_seconds"], 12)
        self.assertIsNone(result["test_process_timeout_seconds"])
        self.assertIn("before starting pytest", Path(result["stderr_log"]).read_text(encoding="utf-8"))
        self.assertEqual(list(self.env.scratch.iterdir()), [])

    def test_rejects_scratch_inside_agent_workspace(self):
        target = self.workspace / "scratch"
        with self.assertRaisesRegex(ValueError, "outside the workspace"):
            LocalEnvironment(self.workspace, scratch=target, isolate_visible_tests=True)
        self.assertFalse(target.exists())
