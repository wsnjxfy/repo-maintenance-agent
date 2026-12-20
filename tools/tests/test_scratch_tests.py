"""run_scratch_tests runs model-authored pytest code outside the workspace."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runtime.local import LocalEnvironment
from tools.handlers import HandlerContext, dispatch
from tools.specs import TOOL_SPECS


class ScratchTestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hj10-scratch-")
        root = Path(self.temp.name)
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "module.py").write_text("VALUE = 42\n", encoding="utf-8")
        self.env = LocalEnvironment(self.workspace, scratch=root / "scratch")
        self.ctx = HandlerContext(
            specs={"run_scratch_tests": TOOL_SPECS["run_scratch_tests"]},
            allowed={"run_scratch_tests"}, outputs=root / "outputs",
            python=sys.executable, test_timeout=60)
        self.ctx.outputs.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_scratch_test_can_import_workspace_and_is_outside_workspace(self):
        code = (
            "from module import VALUE\n\n"
            "def test_value():\n"
            "    assert VALUE == 42\n"
        )
        observation = dispatch("run_scratch_tests", self.env, self.ctx, {"code": code})
        self.assertTrue(observation["ok"], observation)
        result = observation["result"]
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertTrue(Path(result["test_path"]).is_relative_to(self.env.scratch))
        self.assertFalse(list(self.workspace.rglob("test_scratch_*.py")))

    def test_scratch_failure_reports_failed(self):
        code = "def test_bad():\n    assert False\n"
        observation = dispatch("run_scratch_tests", self.env, self.ctx, {"code": code})
        self.assertTrue(observation["ok"], observation)
        result = observation["result"]
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["passed"], 0)

    def test_empty_scratch_code_is_rejected(self):
        observation = dispatch("run_scratch_tests", self.env, self.ctx, {"code": "  "})
        self.assertFalse(observation["ok"])
        self.assertIn("nonempty", observation["error"])


if __name__ == "__main__":
    unittest.main()
