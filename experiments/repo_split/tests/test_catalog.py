from collections import Counter
import tempfile
import unittest

from experiments.repo_split.specs import load_catalog
from tasks.registry import TASKS
from tools.specs import TOOL_SPECS
from tools.toolsets import TOOLSETS


class PublishedCatalogTests(unittest.TestCase):
    def test_clean_checkout_exposes_disjoint_groups(self):
        catalog = load_catalog()
        rows = catalog["instances"]
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({row["repo"].casefold() for row in rows}), 12)
        self.assertEqual(set(catalog["dataset_snapshots"]), {"verified"})
        self.assertEqual({row["dataset"] for row in rows}, {"princeton-nlp/SWE-bench_Verified"})
        self.assertTrue(all(type(row["source_file_count"]) is int and row["source_file_count"] > 0
                            for row in rows))
        self.assertEqual(
            Counter((row["split"], row["source_file_count"] == 1) for row in rows),
            {("dev", True): 4, ("dev", False): 4, ("test", True): 2, ("test", False): 2},
        )
        allowed = {
            "split", "repo", "instance_id", "purpose", "dataset", "official_split",
            "parquet_row_index", "base_commit", "f2p_count", "p2p_count", "source_file_count",
        }
        self.assertTrue(all(set(row) == allowed for row in rows))
        grouped = [entry for entry in TASKS.values() if entry.group]
        self.assertEqual(Counter(entry.group for entry in grouped), {"dev": 8, "test": 4})
        self.assertIn("dev-pylint-7080", TASKS)
        self.assertIn("pylint-7080", TASKS)
        for retired in ("dev-pdm-3250", "dev-dynaconf-1241", "test-tablib-613", "dev-pylint-8898"):
            self.assertNotIn(retired, TASKS)
        for entry in grouped:
            self.assertIn("llm", entry.policies)
            self.assertFalse(entry.locked_toolset)
            self.assertEqual(entry.toolset, "repo-v3")
            self.assertIn("run_visible_tests", entry.default_tools)
            self.assertIn("run_scratch_tests", entry.default_tools)
        self.assertIn("repo-v2", TOOLSETS)
        self.assertIn("repo-v3", TOOLSETS)
        self.assertIn("run_scratch_tests", TOOLSETS["repo-v3"]["tools"])
        self.assertIn("repo-edit", TOOLSETS)
        self.assertNotIn("run_visible_tests", TOOLSETS["repo-edit"]["tools"])
        self.assertFalse(any(TOOL_SPECS[name]["executes_code"]
                             for name in TOOLSETS["repo-edit"]["tools"]))

    def test_missing_local_material_has_a_failed_preflight(self):
        with tempfile.TemporaryDirectory(prefix="hj10-no-data-") as missing:
            checks = TASKS["dev-flask-5014"].preflight({"data_dir": missing})
        self.assertTrue(any(not check["ok"] for check in checks))
