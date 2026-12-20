"""The extended repair fixtures are protected, dev-only additions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from contracts.visibility import Visibility
from experiments.repo_split.task import RepoSplitTask


class RepairProbeTests(unittest.TestCase):
    def test_profile_and_visibility(self):
        for name in ("psf__requests-2931", "pylint-dev__pylint-7080"):
            for group, limit in (("test",120),("dev",60),("dev",120)):
                with TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    (root/"tests").mkdir()
                    (root/".git/info").mkdir(parents=True)
                    original = ("tests/test_a.py::test_main",)
                    proto = dict(visible_test_targets=original,max_actions=limit)
                    task = SimpleNamespace(spec=SimpleNamespace(group=group,instance_id=name),
                                           visibility=Visibility(),problem="no text executed")
                    RepoSplitTask.prepare_behavior_probe(task,root,proto)
                    if group=="test" or limit<120:
                        self.assertNotIn("variant_target",proto)
                        self.assertFalse(list(root.rglob("*.py")))
                        continue
                    path = proto["variant_target"].partition("::")[0]
                    self.assertTrue((root/path).is_file())
                    self.assertFalse(task.visibility.allows_edit(path))
                    self.assertIn("/"+path,(root/".git/info/exclude").read_text("utf8"))
                    if "requests" in name:
                        self.assertEqual(original, proto["regression_targets"])
                        self.assertNotIn(proto["behavior_target"],original)

    def test_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"tests").mkdir()
            f = root/"tests/test_hj10_recursive_variants.py"
            f.write_text("original")
            task = SimpleNamespace(spec=SimpleNamespace(group="dev",instance_id="pylint-dev__pylint-7080"),
                                   visibility=Visibility())
            with self.assertRaises(FileExistsError):
                RepoSplitTask.prepare_behavior_probe(task,root,dict(max_actions=120,visible_test_targets=("target",)))
            self.assertEqual(f.read_text(),"original")
