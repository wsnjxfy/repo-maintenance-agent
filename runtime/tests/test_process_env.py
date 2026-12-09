"""worker_env must expose src-layout packages without hiding the workspace."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runtime.process import pythonpath, worker_env


class WorkerEnvTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hj10-env-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)

    def test_root_layout_keeps_workspace_only(self):
        self.assertEqual(pythonpath(self.workspace), str(self.workspace))

    def test_src_layout_is_added_after_the_workspace(self):
        (self.workspace / "src").mkdir()
        parts = pythonpath(self.workspace).split(os.pathsep)
        self.assertEqual(parts, [str(self.workspace), str(self.workspace / "src")])

    def test_worker_env_uses_the_computed_path_and_no_secrets(self):
        (self.workspace / "src").mkdir()
        env = worker_env(self.workspace, sys.executable)
        self.assertEqual(env["PYTHONPATH"], pythonpath(self.workspace))
        self.assertNotIn("LLM_API_KEY", env)

    def test_worker_env_honors_an_explicit_source_directory(self):
        (self.workspace / "src").mkdir()
        source = self.workspace / "lib"
        source.mkdir()
        env = worker_env(self.workspace, sys.executable, source)
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep), [str(self.workspace), str(source)])


if __name__ == "__main__":
    unittest.main()
