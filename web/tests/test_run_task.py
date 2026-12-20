"""Exercise the shared launch CLI with a scripted toy and mocked workflows."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_core.agent import AGENT_VERSION
from scripts import run_task
from tasks.registry import TaskEntry


class RunTaskTests(unittest.TestCase):
    def test_toy_scripted_resolves_and_records_tools_enabled(self):
        with tempfile.TemporaryDirectory() as temp:
            code = run_task.main(["--task", "toy", "--policy", "scripted",
                                  "--output-dir", temp])
            self.assertEqual(code, 0)
            summary = sorted(Path(temp).glob("*/summary.json"))[-1]
            data = json.loads(summary.read_text(encoding="utf-8"))
            self.assertTrue(data["resolved"])
            self.assertIn("finish", data["tools_enabled"])
            self.assertEqual(data["toolset"], "toy-v2")
            self.assertEqual(data["max_actions"], 60)
            self.assertEqual(data["max_steps"], 60)
            self.assertGreater(data["wall_time_seconds"], 0)
            self.assertEqual(data["agent_version"], AGENT_VERSION)
            self.assertEqual(data["versions"]["agent"], AGENT_VERSION)

    def test_tool_subset_is_honored(self):
        with tempfile.TemporaryDirectory() as temp:
            run_task.main(["--task", "toy", "--policy", "scripted",
                           "--output-dir", temp,
                           "--tools", "list_files,read_lines,replace_text,run_visible_tests,finish"])
            data = json.loads(sorted(Path(temp).glob("*/summary.json"))[-1]
                               .read_text(encoding="utf-8"))
            self.assertNotIn("search_text", data["tools_enabled"])
            self.assertEqual(set(data["tools_enabled"]),
                             {"list_files", "read_lines", "replace_text",
                              "run_visible_tests", "finish"})

    def test_toolset_override_is_honored(self):
        with tempfile.TemporaryDirectory() as temp:
            code = run_task.main(["--task", "toy", "--policy", "scripted",
                                  "--toolset", "repo-v2", "--output-dir", temp,
                                  "--max-steps", "16"])
            self.assertEqual(code, 0)
            data = json.loads(sorted(Path(temp).glob("*/summary.json"))[-1]
                              .read_text(encoding="utf-8"))
            self.assertEqual(data["toolset"], "repo-v2")
            self.assertIn("create_file", data["tools_enabled"])
            self.assertIn("finish", data["tools_enabled"])


class RunTaskWorkflowTests(unittest.TestCase):
    def setUp(self):
        mocked = ExitStack()
        self.addCleanup(mocked.close)
        self.checks = [{"name": "inputs", "ok": True, "detail": "ready"}]
        self.entry = TaskEntry(
            task_id="dev-example",
            title="CLI test fixture",
            toolset="repo-v2",
            default_tools=["list_files", "read_lines", "replace_text", "run_visible_tests", "finish"],
            policies=["scripted", "llm"],
            build=Mock(return_value=SimpleNamespace()),
            preflight=Mock(return_value=self.checks),
        )
        mocked.enter_context(patch.object(run_task, "get_entry", return_value=self.entry))
        self.build_policy = mocked.enter_context(
            patch.object(run_task, "_build_policy", return_value=(None, Mock()))
        )
        self.run = mocked.enter_context(
            patch.object(run_task, "run", return_value=({"resolved": True}, None, None))
        )
        self.argv = ["--task", self.entry.task_id, "--policy", "llm"]

    def test_workflow_defaults_to_baseline(self):
        self.assertEqual(run_task.main(self.argv), 0)

        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.kwargs["workflow"], "baseline")
        self.assertIsNone(self.build_policy.call_args.args[0].max_total_tokens)

    def test_explicit_budget_profile_with_override(self):
        for profile, steps, total in (("standard", 40, 480000), ("extended", 80, 960000)):
            self.assertEqual(run_task.main(self.argv + ["--workflow", "phased", "--phased-budget",
                                                        profile, "--max-actions", "28"]), 0)
            args = self.build_policy.call_args.args[0]
            self.assertEqual((args.max_tokens, args.max_total_tokens, args.budget_usd), (32768, total, 0.5))
            opts = self.run.call_args.kwargs
            self.assertEqual((opts["max_steps"], opts["max_actions"], opts["wall_time_seconds"]),
                             (steps, 28, 1200))

    def test_budget_profiles_do_not_apply_to_baseline(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            run_task.main(self.argv + ["--phased-budget", "extended"])
        self.run.assert_not_called()

    def test_long_profile_limits_and_manual_override(self):
        argv = self.argv + ["--workflow", "phased", "--phased-budget", "extended-long"]
        for flags, caps in (([], (7200, 600, 180)),
                            (["--wall-time-seconds", "5000", "--request-timeout-seconds", "300",
                              "--visible-test-timeout-seconds", "75"], (5000, 300, 75))):
            self.assertEqual(run_task.main(argv + flags), 0)
            args = self.build_policy.call_args.args[0]
            task = self.run.call_args.args[0]
            self.assertEqual((self.run.call_args.kwargs["wall_time_seconds"],
                              args.request_timeout_seconds, task.protocol["test_timeout_seconds"]), caps)
            self.assertEqual((args.max_actions, args.max_steps, args.max_total_tokens), (60, 80, 960000))

    def test_timeout_options_are_positive_and_phased_only(self):
        for option in ("--request-timeout-seconds", "--visible-test-timeout-seconds"):
            for flags in ([option, "100"], ["--workflow", "phased", option, "0"]):
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    run_task.main(self.argv + flags)
        self.run.assert_not_called()

    def test_phased_workflow_passes_through_with_selected_tools(self):
        selected = ["read_lines", "replace_text", "run_visible_tests", "finish"]
        code = run_task.main(
            self.argv + ["--workflow", "phased", "--tools", ",".join(selected)]
        )
        self.assertEqual(code, 0)

        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.kwargs["workflow"], "phased")
        self.assertEqual(self.run.call_args.kwargs["tools"], selected)

    def test_phased_preflight_skips_policy_and_run(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = run_task.main(self.argv + ["--workflow", "phased", "--preflight"])

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["checks"], self.checks)
        self.entry.preflight.assert_called_once()
        self.build_policy.assert_not_called()
        self.run.assert_not_called()

    def test_phased_rejects_unsupported_policy_toolset_or_missing_tools(self):
        invalid_options = [
            (["--policy", "scripted"], "llm"),
            (["--toolset", "repo-v1"], "repo-v2"),
            (["--tools", "list_files,finish"], "run_visible_tests"),
            (["--tools", "list_files,run_visible_tests"], "finish"),
            (["--tools", "replace_text,run_visible_tests,finish"], "read_lines"),
            (["--tools", "read_lines,run_visible_tests,finish"], "editing tool"),
        ]
        for preflight in ([], ["--preflight"]):
            for options, required in invalid_options:
                with self.subTest(preflight=bool(preflight), options=options):
                    error = io.StringIO()
                    with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
                        run_task.main(self.argv + ["--workflow", "phased"] + options + preflight)

                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn(required, error.getvalue().splitlines()[-1])

        self.entry.preflight.assert_not_called()
        self.build_policy.assert_not_called()
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
