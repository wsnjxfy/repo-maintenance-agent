"""Bootstrap tests for build-generated sample modules."""

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from experiments.verified_samples.build import (
    PYTEST_VERSION, PYTEST_VERSION_TUPLE, materialize,
)


class MaterializeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hj10-build-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)

    def test_pytest_version_module_is_importable(self):
        self.assertEqual(materialize(self.workspace, "pytest"),
                         ["src/_pytest/_version.py"])
        target = self.workspace / "src/_pytest/_version.py"
        spec = importlib.util.spec_from_file_location("sample_version", target)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.version, PYTEST_VERSION)
        self.assertEqual(module.version_tuple, PYTEST_VERSION_TUPLE)

    def test_other_samples_need_no_generated_files(self):
        for package in ("flask", "sympy", "pylint"):
            with self.subTest(package=package):
                self.assertEqual(materialize(self.workspace, package), [])
        self.assertEqual([path for path in self.workspace.rglob("*")], [])

    def test_existing_generated_file_is_kept(self):
        target = self.workspace / "src/_pytest/_version.py"
        target.parent.mkdir(parents=True)
        target.write_text("version = '9.9.9'\n", encoding="utf-8")
        self.assertEqual(materialize(self.workspace, "pytest"), [])
        self.assertEqual(target.read_text(encoding="utf-8"), "version = '9.9.9'\n")


if __name__ == "__main__":
    unittest.main()
