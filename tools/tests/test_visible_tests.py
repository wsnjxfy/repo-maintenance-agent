"""run_visible_tests clamps a model timeout to the task protocol maximum."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runtime.local import LocalEnvironment
from tools.handlers import HandlerContext, dispatch
from tools.specs import TOOL_SPECS
from tools.toolsets import tool_names


class VisibleTestTimeoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hj10-visible-")
        root = Path(self.temp.name)
        self.workspace = root / "workspace"
        (self.workspace / "tests").mkdir(parents=True)
        (self.workspace / "tests" / "test_ok.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8")
        self.env = LocalEnvironment(self.workspace, scratch=root / "scratch")
        specs = {name: TOOL_SPECS[name] for name in tool_names("toy-v2")}
        self.ctx = HandlerContext(specs=specs, allowed=set(specs),
                                  outputs=root / "outputs",
                                  python=sys.executable, test_timeout=60)
        self.ctx.outputs.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_timeout_above_protocol_is_clamped(self):
        observation = dispatch("run_visible_tests", self.env, self.ctx,
                               {"paths": ["tests/test_ok.py"], "timeout_seconds": 600})
        self.assertTrue(observation["ok"], observation)
        self.assertEqual(observation["result"]["timeout_seconds"], 60)
        self.assertEqual(observation["result"]["status"], "passed")

    def test_omitted_timeout_uses_protocol_maximum(self):
        observation = dispatch("run_visible_tests", self.env, self.ctx,
                               {"paths": ["tests/test_ok.py"]})
        self.assertTrue(observation["ok"], observation)
        self.assertEqual(observation["result"]["timeout_seconds"], 60)

    def test_nonpositive_timeout_is_rejected(self):
        observation = dispatch("run_visible_tests", self.env, self.ctx,
                               {"paths": ["tests/test_ok.py"], "timeout_seconds": 0})
        self.assertFalse(observation["ok"])
        self.assertIn("positive", observation["error"])

    def test_xfail_is_not_counted_as_skipped(self):
        (self.workspace / "tests" / "test_xfail.py").write_text(
            "import pytest\n\n"
            "def test_ok():\n    assert True\n\n"
            "@pytest.mark.xfail\n"
            "def test_known_bad():\n    assert False\n",
            encoding="utf-8")
        observation = dispatch("run_visible_tests", self.env, self.ctx,
                               {"paths": ["tests/test_xfail.py"]})
        self.assertTrue(observation["ok"], observation)
        result = observation["result"]
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["xfailed"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(result["skipped"], 0)

    def test_true_skip_is_still_counted_as_skipped(self):
        (self.workspace / "tests" / "test_skip.py").write_text(
            "import pytest\n\n"
            "def test_ok():\n    assert True\n\n"
            "@pytest.mark.skip(reason='not applicable')\n"
            "def test_skip():\n    assert False\n",
            encoding="utf-8")
        observation = dispatch("run_visible_tests", self.env, self.ctx,
                               {"paths": ["tests/test_skip.py"]})
        self.assertTrue(observation["ok"], observation)
        result = observation["result"]
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["xfailed"], 0)

    def test_missing_file_is_suggested_with_requested_selector_and_effective_timeout(self):
        self.ctx.initial_paths = frozenset({"tests/test_ok.py"})
        self.ctx.visible_test_targets = ("tests/test_ok.py::test_other",)
        with patch.object(self.env, "run") as run:
            observation = dispatch(
                "run_visible_tests", self.env, self.ctx,
                {"paths": ["test_ok.py::TestExample::test_ok[parameter]"], "timeout_seconds": 600},
            )
        run.assert_not_called()
        self.assertFalse(observation["ok"])
        self.assertEqual(observation["error_code"], "target_missing")
        self.assertEqual(observation["target_correction"], {
            "paths": ["tests/test_ok.py::TestExample::test_ok[parameter]"],
            "timeout_seconds": 60,
        })

    def test_ambiguous_file_does_not_get_automatically_selected(self):
        (self.workspace / "old").mkdir()
        (self.workspace / "old" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
        self.ctx.initial_paths = frozenset({"tests/test_ok.py", "old/test_ok.py"})
        self.ctx.visible_test_targets = ("tests/test_ok.py::test_ok",)
        with patch.object(self.env, "run") as run:
            observation = dispatch("run_visible_tests", self.env, self.ctx, {"paths": ["test_ok.py"]})
        run.assert_not_called()
        self.assertEqual(observation["error_code"], "target_missing")
        self.assertNotIn("target_correction", observation)

    def test_missing_bare_file_without_single_configured_node_is_not_corrected(self):
        self.ctx.initial_paths = frozenset({"tests/test_ok.py"})
        with patch.object(self.env, "run") as run:
            for targets in ((), ("tests/test_ok.py::test_ok", "tests/test_ok.py::test_other")):
                with self.subTest(targets=targets):
                    self.ctx.visible_test_targets = targets
                    observation = dispatch("run_visible_tests", self.env, self.ctx,
                                           {"paths": ["test_ok.py"]})
                    self.assertEqual(observation["error_code"], "target_missing")
                    self.assertNotIn("target_correction", observation)
        run.assert_not_called()

    def test_globs_and_files_outside_initial_inventory_are_not_corrected(self):
        with patch.object(self.env, "run") as run:
            for inventory, path in (
                ({"tests/test_ok.py"}, "test_*.py::test_ok"),
                ({"tests/test_ok.py"}, "../test_ok.py::test_ok"),
                ({"public.py"}, "test_ok.py::test_ok"),
            ):
                with self.subTest(path=path):
                    self.ctx.initial_paths = frozenset(inventory)
                    observation = dispatch("run_visible_tests", self.env, self.ctx,
                                           {"paths": [path]})
                    self.assertFalse(observation["ok"])
                    self.assertNotIn("target_correction", observation)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
