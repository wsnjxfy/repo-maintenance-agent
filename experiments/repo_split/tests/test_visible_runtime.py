"""No benchmark data or installed benchmark runtimes required."""

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from contracts.visibility import Visibility
from experiments.repo_split.probes import PROBES, public_probe
from experiments.repo_split.task import RepoSplitTask, check_native_recipe


class PublicPreparationTests(unittest.TestCase):
    def test_public_examples_require_unambiguous_markers_and_dev_scope(self):
        issues = ["\n".join(p.markers) for p in PROBES]
        self.assertIsNone(public_probe("no runnable example"))
        self.assertIsNone(public_probe("\n".join(issues)))
        for issue, probe in zip(issues, PROBES):
            with self.subTest(target=probe.target), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = probe.target.partition("::")[0]
                (root/path).parent.mkdir(parents=True)
                (root/".git/info").mkdir(parents=True)
                task = SimpleNamespace(spec=SimpleNamespace(group="other", instance_id="fixture"),
                                       visibility=Visibility(), problem=issue + "\nUNTRUSTED_PAYLOAD")
                protocol = {}
                RepoSplitTask.prepare_behavior_probe(task, root, protocol)
                self.assertEqual(protocol, {})
                self.assertFalse((root/path).exists())
                task.spec.group = "dev"
                RepoSplitTask.prepare_behavior_probe(task, root, protocol)
                self.assertEqual(protocol["visible_test_targets"], (probe.target,))
                self.assertEqual(protocol["regression_targets"], probe.regression)
                self.assertNotIn("UNTRUSTED_PAYLOAD", (root/path).read_text(encoding="utf-8"))
                self.assertFalse(task.visibility.allows_edit(path))
                self.assertIn("/"+path, (root/".git/info/exclude").read_text(encoding="utf-8"))
                with self.assertRaises(FileExistsError):
                    RepoSplitTask.prepare_behavior_probe(task, root, protocol)

    def test_active_fixtures_are_protected_and_excluded(self):
        for instance, path in (("sphinx-doc__sphinx-10673", "tests/test_hj10_sphinx_10673.py"),
                               ("django__django-12155", "tests/admin_docs/conftest.py"),
                               ("pylint-dev__pylint-7080", "tests/test_hj10_public_recursive_ignore.py")):
            with self.subTest(instance=instance), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/path).parent.mkdir(parents=True)
                (root/".git/info").mkdir(parents=True)
                task = SimpleNamespace(spec=SimpleNamespace(instance_id=instance),
                                       protocol={"calibrate_public_runtime":True})
                RepoSplitTask.prepare_visible_tests(task,root)
                self.assertTrue((root/path).is_file())
                self.assertFalse(Visibility().allows_edit(path))
                self.assertIn("/"+path,(root/".git/info/exclude").read_text(encoding="utf-8"))
                with self.assertRaises(FileExistsError):
                    RepoSplitTask.prepare_visible_tests(task,root)

    def test_installed_wheel_must_agree_with_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            instance = "scikit-learn__scikit-learn-25102"
            meta = home/".venv/Lib/site-packages/scikit_learn-1.2.2.dist-info/METADATA"
            meta.parent.mkdir(parents=True)
            for version in ("1.3.0","1.2.2"):
                meta.write_text(f"Name: scikit-learn\nVersion: {version}\n",encoding="utf-8")
                if version == "1.3.0":
                    with self.assertRaisesRegex(ValueError, "1.2.2"):
                        check_native_recipe(home, instance)
                else:
                    self.assertEqual(check_native_recipe(home,instance), "scikit-learn==1.2.2")
