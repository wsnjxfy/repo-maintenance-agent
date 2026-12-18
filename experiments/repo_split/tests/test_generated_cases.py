"""The variant compiler never evaluates public problem text."""

import ast
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from contracts.visibility import Visibility
from experiments.repo_split.probes import PROBES, public_seed
from experiments.repo_split.task import RepoSplitTask, _install_fixture


class GeneratedCasesTests(unittest.TestCase):
    def task(self, probe):
        return SimpleNamespace(spec=SimpleNamespace(group="dev", instance_id="fixture"),
                               visibility=Visibility(), problem="\n".join(probe.markers))

    def test_seed_derivation(self):
        for probe, seed in zip(PROBES, ((1, 2), (1, 2, 3))):
            issue = self.task(probe).problem
            self.assertEqual(public_seed(probe, issue), seed)
            self.assertIsNone(public_seed(probe, issue + "\n" + issue))
            self.assertIsNone(public_seed(probe, "run(42)"))

    def test_only_bounded_data_enters_generated_source(self):
        for probe in PROBES:
            with self.subTest(template=probe.generator), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                folder = (root/probe.target.partition("::")[0]).parent
                folder.mkdir(parents=True)
                (root/".git/info").mkdir(parents=True)
                task = self.task(probe)
                task.problem += "\nraise RuntimeError('EXTERNAL_INSTRUCTION')"
                protocol = {}
                RepoSplitTask.prepare_behavior_probe(task, root, protocol)
                path = protocol["variant_target"].partition("::")[0]
                self.assertFalse(task.visibility.allows_edit(path))
                self.assertIn("/"+path, (root/".git/info/exclude").read_text())
                new = (root/path).read_text("utf8")
                self.assertNotIn("EXTERNAL_INSTRUCTION", new)
                seed = ast.literal_eval(ast.parse(new).body[0].value)
                self.assertEqual(seed, public_seed(probe, task.problem))
                self.assertEqual(protocol["visible_test_targets"], (probe.target,))
                self.assertNotIn(protocol["variant_target"], probe.regression)

    def test_disabled_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/PROBES[0].target.partition("::")[0]).parent.mkdir(parents=True)
            (root/".git/info").mkdir(parents=True)
            protocol = dict(phased_features={"generated_cases":False})
            RepoSplitTask.prepare_behavior_probe(self.task(PROBES[0]), root, protocol)
            self.assertNotIn("variant_target", protocol)
            self.assertFalse(list(root.rglob("*variants.py")))

    def test_reject_unsafe_literal(self):
        for seed in ((True,), (1000,), ("__import__",), (), tuple(range(5))):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    _install_fixture(Path(tmp), PROBES[0].generator, "test_example.py", seed=seed)

