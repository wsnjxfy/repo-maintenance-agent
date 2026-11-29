"""run_visible_tests clamps a model timeout to the task protocol maximum."""

from pathlib import Path
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
