"""Exercise the shared runner with synthetic model replies and visible tests."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_core.llm import LLMPolicy
from contracts.evaluation import evaluation_result
from contracts.visibility import Visibility
from mvp.toy_task import ToyTask
from run import run
from runtime.local import LocalEnvironment
from tools.toolsets import tool_names


TARGET = "tests/test_visible.py::TestTimeoutMaintenance::test_configuration_timeout"
READ = {"tool": "read_lines", "args": {"path": "config.py", "start": 4, "end": 5}}
FINISH = {"tool": "finish", "args": {"reason": "submit the candidate"}}
TEST = {"tool": "run_visible_tests", "args": {"paths": [TARGET], "timeout_seconds": 10}}
TEST_FILE = TARGET.split("::", 1)[0]
TEST_READ = {"tool": "read_lines", "args": {"path": TEST_FILE, "start": 10, "end": 15}}
SOURCE_READ = {"tool": "read_lines", "args": {"path": "config.py", "start": 1, "end": 3}}
TEST_SEARCH = {"tool": "search_text", "args": {"path": TEST_FILE, "query": "test_configuration_timeout"}}
DIFF = {"tool": "show_diff", "args": {"path": "config.py"}}
_RUN_WORKSPACE_COMMAND = LocalEnvironment.run


def replace(old, new):
    return {"tool": "replace_text",
            "args": {"path": "config.py", "old": f"    return {old}\n",
                     "new": f"    return {new}\n"}}


class FakeTransport:
    def __init__(self, actions):
        self.actions = iter(actions)
        self.payloads = []

    def __call__(self, payload):
        self.payloads.append(payload)
        action = next(self.actions, None)
        if action is None:
            raise AssertionError("unexpected additional model request")
        if callable(action):
            return action(payload)
        return {
            "choices": [{"message": {"content": json.dumps(action)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }


class FakeVisibleTests:
    """Provide pytest process evidence without executing benchmark samples."""

    def __init__(self, *, collect=True, first_result=None):
        self.collect = collect
        self.first_result = first_result
        self.executions = []

    def __call__(self, env, command, *, timeout, logs=None):
        junit_option = next((arg for arg in command if arg.startswith("--junitxml=")), None)
        if junit_option is None:
            return _RUN_WORKSPACE_COMMAND(env, command, timeout=timeout, logs=logs)
        junit = Path(junit_option.split("=", 1)[1])
        paths = command[command.index(junit_option) + 1:]
        source = (env.workspace / "config.py").read_text(encoding="utf-8")
        self.executions.append((paths, source, timeout))
        if len(self.executions) == 1 and self.first_result is not None:
            return self.first_result
        if not self.collect:
            cache = env.workspace / ".pytest_cache"
            cache.mkdir(exist_ok=True)
            (cache / "marker").write_text("generated during collection", encoding="utf-8")
            return {"stdout": "collected 0 items\n", "stderr": "", "timed_out": False,
                    "returncode": 5}
        failed = "    return 12\n" not in source
        result = '<failure message="expected configured timeout"/>' if failed else ""
        junit.write_text(f"<testsuite><testcase>{result}</testcase></testsuite>",
                         encoding="utf-8")
        return {"stdout": "collected 1 item\n", "stderr": "", "timed_out": False,
                "returncode": int(failed)}


class PhasedWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hj10-workflow-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_fixture(self, actions, *, visible=None, policy_options=None, task=None, **options):
        transport = FakeTransport(actions)
        if task is None:
            task = ToyTask(toolset="repo-v2", protocol={"test_timeout_seconds": 60})
        tools = tool_names("repo-v2")
        policy = LLMPolicy(task.problem, model="offline-workflow-test", transport=transport,
                           tools=tools, toolset="repo-v2", test_timeout=60,
                           **(policy_options or {}))
        run_options = {"output_root": self.root, "max_steps": 40, "max_actions": 30,
                       "wall_time_seconds": 1200, **options}
        with (
            patch.object(ToyTask, "evaluate", return_value=evaluation_result(resolved=False)),
            patch("run.LocalEnvironment.run", autospec=True,
                  side_effect=visible if visible is not None else FakeVisibleTests()),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            summary, history, output = run(task, policy=policy, tools=tools, **run_options)
        return summary, history, output, transport

    def fixture_with_root_test(self):
        source = self.root / "fixture"
        source.mkdir()
        (source / "config.py").write_text(
            '"""Test fixture."""\n\n\ndef value():\n    return 5\n', encoding="utf-8")
        (source / "test_requests.py").write_text(
            "from config import value\n\ndef test_value():\n    assert value() == 12\n",
            encoding="utf-8")
        target = "test_requests.py::test_value"
        task = ToyTask(toolset="repo-v2", protocol={"test_timeout_seconds": 60,
                                                   "visible_test_targets": (target,)},
                       visibility=Visibility())
        return source, task, target

    def test_missing_public_file_is_corrected_before_source_repair(self):
        source, task, target = self.fixture_with_root_test()
        requested = {"tool": "run_visible_tests",
                     "args": {"paths": ["tests/test_requests.py"], "timeout_seconds": 600}}
        visible = FakeVisibleTests()
        actions = [READ, replace(5, 6), requested]
        with patch("mvp.toy_task.FIXTURE", source):
            summary, history, output, transport = self.run_fixture(
                [*actions, replace(6, 12)], task=task, visible=visible, workflow="phased")
            baseline_visible = FakeVisibleTests()
            baseline, baseline_history, _, _ = self.run_fixture(
                [*actions, FINISH], task=task, visible=baseline_visible, workflow="baseline")

        self.assertEqual(summary["status"], "completed")
        self.assertEqual(len(transport.payloads), 4)
        self.assertEqual(summary["tool_versions"]["run_visible_tests"], 2)
        self.assertEqual(summary["workflow"]["version"], 4)
        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["target_correction"], {
            "requested_paths": ["tests/test_requests.py"], "corrected_paths": [target],
            "effective_timeout": 60, "step": 3, "attempt_step": 4,
        })
        self.assertEqual(verification["status"], "passed")
        self.assertEqual((verification["first_step"], verification["repair_step"],
                          verification["retest_step"]), (4, 5, 6))
        self.assertEqual(verification["first_outcome"], "failed")
        self.assertEqual(verification["paths"], [target])
        tests = [event for event in history if event["action"]["tool"] == "run_visible_tests"]
        self.assertEqual(tests[0]["observation"]["error_code"], "target_missing")
        self.assertEqual([event["source_revision"] for event in tests], [1, 1, 2])
        self.assertEqual([event["action_source"] for event in tests], ["model", "controller", "controller"])
        self.assertTrue(all("llm" not in event for event in tests[1:]))
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([target], 60), ([target], 60)])
        self.assertIn("    return 6\n", visible.executions[0][1])
        self.assertIn("    return 12\n", visible.executions[1][1])
        self.assertIn(b"+    return 12", (output / "final.patch").read_bytes())
        self.assertEqual(baseline["status"], "completed")
        self.assertEqual(baseline_history[2]["observation"]["error_code"], "target_missing")
        self.assertEqual(baseline_visible.executions, [])

    def test_missing_generic_directory_uses_configured_node_and_retests_after_edit(self):
        source, task, target = self.fixture_with_root_test()
        requested = {"tool": "run_visible_tests", "args": {"paths": ["tests"], "timeout_seconds": 3}}
        visible = FakeVisibleTests()
        with patch("mvp.toy_task.FIXTURE", source):
            summary, history, _, transport = self.run_fixture(
                [READ, replace(5, 6), requested, replace(6, 12)],
                task=task, visible=visible, workflow="phased")

        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(verification["first_outcome"], "failed")
        self.assertEqual(verification["target_correction"], {
            "requested_paths": ["tests"], "corrected_paths": [target], "effective_timeout": 60,
            "step": 3, "attempt_step": 4, "trigger": "missing_generic_target",
        })
        self.assertEqual((verification["repair_step"], verification["retest_step"]), (5, 6))
        self.assertEqual(history[2]["observation"]["error_code"], "target_missing")
        self.assertEqual([history[i]["source_revision"] for i in (2, 3, 5)], [1, 1, 2])
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([target], 60), ([target], 60)])
        self.assertEqual(len(transport.payloads), 4)

    def test_invalid_broad_target_uses_narrow_configured_node_with_task_timeout(self):
        requested = {"tool": "run_visible_tests",
                     "args": {"paths": ["tests/test_visible.py"], "timeout_seconds": 3}}
        task = ToyTask(toolset="repo-v2", protocol={
            "test_timeout_seconds": 60, "visible_test_targets": (TARGET,),
        })
        for trigger, returncode in (("timeout", 1), ("no_tests", 5), ("collection_error", 2)):
            with self.subTest(trigger=trigger):
                visible = FakeVisibleTests(first_result={
                    "stdout": "", "stderr": "", "timed_out": trigger == "timeout",
                    "returncode": returncode,
                })
                summary, history, _, transport = self.run_fixture(
                    [READ, replace(5, 12), requested],
                    task=task, visible=visible, workflow="phased")

                verification = summary["workflow"]["verification"]
                self.assertEqual(verification["target_correction"]["trigger"], trigger)
                self.assertEqual(verification["status"], "passed")
                self.assertIsNone(verification["repair_step"])
                self.assertEqual(history[3]["action_source"], "controller")
                self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                                 [(["tests/test_visible.py"], 3), ([TARGET], 60)])
                self.assertEqual(len(transport.payloads), 3)

    def test_passing_general_suite_still_runs_configured_public_probe(self):
        requested = {"tool": "run_visible_tests",
                     "args": {"paths": ["tests/test_visible.py"], "timeout_seconds": 10}}
        task = ToyTask(toolset="repo-v2", protocol={
            "test_timeout_seconds": 60, "visible_test_targets": (TARGET,),
        })
        visible = FakeVisibleTests()
        summary, history, _, transport = self.run_fixture(
            [READ, replace(5, 12), requested], task=task, visible=visible, workflow="phased")

        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(verification["target_correction"]["trigger"], "configured_probe_after_pass")
        self.assertEqual(history[3]["action_source"], "controller")
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [(["tests/test_visible.py"], 10), ([TARGET], 60)])
        self.assertEqual(len(transport.payloads), 3)

    def test_failed_fallback_is_not_repeated(self):
        source, task, target = self.fixture_with_root_test()
        requested = {"tool": "run_visible_tests", "args": {"paths": ["testing"]}}
        visible = FakeVisibleTests(collect=False)
        with patch("mvp.toy_task.FIXTURE", source):
            summary, history, _, transport = self.run_fixture(
                [READ, replace(5, 12), requested], task=task, visible=visible, workflow="phased")

        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "invalid")
        self.assertEqual(verification["target_correction"]["attempt_step"], 4)
        self.assertEqual(history[-1]["observation"]["result"]["status"], "no_tests")
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([target], 60)])
        self.assertEqual(len(transport.payloads), 3)
        self.assertIsNone(verification["repair_step"])

    def test_configured_target_is_not_repeated_and_unsafe_fallbacks_are_ignored(self):
        for target in (TARGET, "/test_public.py::test_example", "../test_public.py::test_example",
                       "tests/test_*.py::test_example", "tests/test_visible.py"):
            with self.subTest(target=target):
                task = ToyTask(toolset="repo-v2", protocol={
                    "test_timeout_seconds": 60, "visible_test_targets": (target,),
                })
                visible = FakeVisibleTests(collect=False)
                summary, _, _, _ = self.run_fixture(
                    [READ, replace(5, 12), TEST], task=task, visible=visible, workflow="phased")
                self.assertEqual(summary["workflow"]["verification"]["status"], "invalid")
                self.assertIsNone(summary["workflow"]["verification"]["target_correction"])
                self.assertEqual(len(visible.executions), 1)

    def test_default_matches_explicit_baseline(self):
        actions = [READ, replace(5, 12), FINISH]
        default, default_history, default_output, default_transport = self.run_fixture(actions)
        baseline, baseline_history, baseline_output, baseline_transport = self.run_fixture(
            actions, workflow="baseline")

        self.assertEqual(default["status"], "completed")
        self.assertEqual(baseline["status"], "completed")
        self.assertNotIn("workflow", default)
        self.assertNotIn("workflow", baseline)
        self.assertEqual([event["action"]["tool"] for event in default_history],
                         [action["tool"] for action in actions])
        self.assertEqual([event["action"] for event in default_history],
                         [event["action"] for event in baseline_history])
        self.assertEqual(default_transport.payloads, baseline_transport.payloads)
        self.assertEqual((default_output / "final.patch").read_bytes(),
                         (baseline_output / "final.patch").read_bytes())

    def test_reruns_same_visible_target_after_repair(self):
        visible = FakeVisibleTests()
        task = ToyTask(toolset="repo-v2", protocol={
            "test_timeout_seconds": 60,
            "visible_test_targets": ("tests/test_visible.py::TestTimeoutMaintenance::test_default_timeout",),
        })
        summary, history, output, transport = self.run_fixture(
            [READ, replace(5, 6), TEST, replace(6, 12)],
            task=task, visible=visible, workflow="phased")

        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["workflow"]["name"], "phased")
        self.assertEqual(summary["workflow"]["first_edit_step"], 2)
        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "passed")
        self.assertIsNone(verification["target_correction"])
        self.assertEqual(verification["first_step"], 3)
        self.assertEqual(verification["repair_step"], 4)
        self.assertEqual(verification["retest_step"], 5)
        self.assertEqual(verification["paths"], [TARGET])
        tests = [event for event in history if event["action"]["tool"] == "run_visible_tests"]
        self.assertEqual([event["action"]["args"]["paths"] for event in tests],
                         [[TARGET], [TARGET]])
        self.assertEqual([event["observation"]["result"]["status"] for event in tests],
                         ["failed", "passed"])
        self.assertEqual([event["action_source"] for event in tests], ["model", "controller"])
        self.assertNotIn("llm", tests[-1])
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([TARGET], 10), ([TARGET], 10)])
        self.assertIn("    return 6\n", visible.executions[0][1])
        self.assertIn("    return 12\n", visible.executions[1][1])
        self.assertEqual(summary["model_calls"], 4)
        self.assertEqual(len(transport.payloads), 4)
        self.assertEqual(history[-1]["action"]["tool"], "finish")
        self.assertEqual(history[-1]["action_source"], "controller")
        self.assertNotIn("llm", history[-1])
        self.assertIn(b"+    return 12", (output / "final.patch").read_bytes())
        events = [json.loads(line) for line in
                  (output / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([event["action_source"] for event in events],
                         [event["action_source"] for event in history])
        self.assertTrue(all(event["workflow_phase"] for event in events))

    def test_repair_can_inspect_failed_test_and_current_diff_without_widening_scope(self):
        visible = FakeVisibleTests()
        unrelated = {"tool": "search_text", "args": {"path": "client.py", "query": "timeout"}}
        broad = {"tool": "search_text", "args": {"query": "timeout"}}
        third_test_inspection = {"tool": "find_symbol",
                                 "args": {"path": TEST_FILE, "symbol": "test_configuration_timeout"}}
        summary, history, output, _ = self.run_fixture(
            [READ, replace(5, 6), TEST, unrelated, broad, TEST_SEARCH, TEST_READ, DIFF,
             third_test_inspection, DIFF, SOURCE_READ, replace(6, 12)],
            visible=visible, workflow="phased")

        verification = summary["workflow"]["verification"]
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(verification["first_outcome"], "failed")
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(verification["repair_inspections"], {"test": 2, "source": 1, "diff": 1})
        blocked = (history[3], history[4], history[8], history[9])
        self.assertEqual([event["observation"].get("kind") for event in blocked], ["workflow"] * 4)
        self.assertTrue(all(event["observation"]["ok"] for event in history[5:8]))
        self.assertTrue(history[10]["observation"]["ok"])
        self.assertTrue(history[11]["observation"]["ok"])
        self.assertEqual(history[12]["action_source"], "controller")
        self.assertEqual(history[12]["action"]["args"], TEST["args"])
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([TARGET], 10), ([TARGET], 10)])
        self.assertNotIn(TEST_FILE.encode(), (output / "final.patch").read_bytes())

    def test_directory_with_python_suffix_does_not_grant_repair_inspection(self):
        source, task, _ = self.fixture_with_root_test()
        suite = source / "suite.py"
        suite.mkdir()
        (suite / "test_value.py").write_text("def test_value():\n    assert False\n", encoding="utf-8")
        test = {"tool": "run_visible_tests", "args": {"paths": ["suite.py"], "timeout_seconds": 10}}
        search = {"tool": "search_text", "args": {"path": "suite.py", "query": "test_value"}}
        with patch("mvp.toy_task.FIXTURE", source):
            summary, history, _, _ = self.run_fixture(
                [READ, replace(5, 6), test, search, replace(6, 12)], task=task, workflow="phased")

        self.assertEqual(history[3]["observation"]["kind"], "workflow")
        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["repair_inspections"]["test"], 0)
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(history[5]["action"]["args"], test["args"])

    def test_optional_repair_inspection_cannot_consume_last_edit_and_retest_actions(self):
        visible = FakeVisibleTests()
        summary, history, _, _ = self.run_fixture(
            [READ, replace(5, 6), TEST, TEST_READ, SOURCE_READ, DIFF,
             TEST_SEARCH, replace(6, 12)],
            visible=visible, workflow="phased", max_actions=8)

        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["actions"], 8)
        self.assertTrue(all(event["observation"]["ok"] for event in history[3:6]))
        self.assertEqual(history[6]["observation"]["kind"], "workflow")
        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(verification["repair_inspections"], {"test": 1, "source": 1, "diff": 1})
        self.assertEqual(history[8]["action_source"], "controller")
        self.assertEqual(history[8]["action"]["args"], TEST["args"])
        self.assertEqual([(paths, timeout) for paths, _, timeout in visible.executions],
                         [([TARGET], 10), ([TARGET], 10)])

    def test_three_dispatched_tool_errors_still_stop_the_agent(self):
        bad_read = {"tool": "read_lines", "args": {"path": "missing.py"}}
        summary, history, _, transport = self.run_fixture(
            [READ, bad_read, READ, bad_read, READ, bad_read, replace(5, 12)], workflow="phased")

        self.assertEqual(summary["status"], "policy_failed")
        self.assertEqual(summary["actions"], 4)
        self.assertEqual(len(transport.payloads), 6)
        self.assertEqual([event["observation"].get("kind") for event in history[1:]],
                         ["tool", "workflow", "tool", "workflow", "tool"])
        self.assertIsNone(summary["workflow"]["first_edit_step"])

    def test_collection_failure_is_invalid_even_if_test_creates_cache(self):
        visible = FakeVisibleTests(collect=False)
        summary, history, output, transport = self.run_fixture(
            [READ, replace(5, 12), TEST], visible=visible, workflow="phased")

        self.assertEqual(summary["workflow"]["first_edit_step"], 2)
        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["status"], "invalid")
        self.assertEqual(verification["first_step"], 3)
        self.assertEqual(verification["first_paths"], [TARGET])
        self.assertIsNone(verification["repair_step"])
        self.assertIsNone(verification["retest_step"])
        self.assertEqual(len(transport.payloads), 3)
        tests = [event for event in history if event["action"]["tool"] == "run_visible_tests"]
        self.assertEqual([event["observation"]["result"]["status"] for event in tests],
                         ["no_tests"])
        self.assertEqual([paths for paths, _, _ in visible.executions], [[TARGET]])
        self.assertTrue((output / "workspace" / ".pytest_cache" / "marker").is_file())
        candidate = (output / "final.patch").read_bytes()
        self.assertIn(b"+    return 12", candidate)
        self.assertNotIn(b".pytest_cache", candidate)

    def test_edit_reporting_same_bytes_does_not_trigger_verification(self):
        unchanged = {"tool": "edit_lines",
                     "args": {"path": "config.py", "start": 5, "end": 5, "new": "    return 5"}}
        summary, _, _, transport = self.run_fixture(
            [READ, unchanged, replace(5, 12), TEST], workflow="phased")

        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["workflow"]["first_edit_step"], 3)
        self.assertEqual(summary["workflow"]["verification"]["first_step"], 4)
        self.assertEqual(summary["workflow"]["verification"]["status"], "passed")
        self.assertEqual(len(transport.payloads), 4)

    def test_location_stops_after_twelve_actions_without_an_editable_candidate(self):
        searches = [{"tool": "search_text", "args": {"query": f"not-present-{index}"}}
                    for index in range(13)]
        summary, history, output, transport = self.run_fixture(searches, workflow="phased")

        self.assertEqual(len(transport.payloads), 12)
        self.assertEqual(summary["actions"], 12)
        self.assertEqual([event["action"]["args"] for event in history
                          if event["action"]["tool"] == "search_text"],
                         [action["args"] for action in searches[:12]])
        self.assertIsNone(summary["workflow"]["first_edit_step"])
        self.assertEqual(summary["workflow"]["verification"]["status"], "not_run")
        self.assertEqual((output / "final.patch").read_bytes(), b"")

    def test_recent_identical_read_is_reused_without_spending_a_tool_action(self):
        summary, history, _, transport = self.run_fixture(
            [READ, READ, replace(5, 12), TEST], workflow="phased")

        blocked = history[1]["observation"]
        self.assertEqual(blocked["kind"], "workflow")
        self.assertIn("1", blocked["error"])
        self.assertEqual(summary["actions"], 3)
        self.assertEqual(len(transport.payloads), 4)
        self.assertEqual(summary["workflow"]["verification"]["status"], "passed")

    def test_same_precheck_target_runs_when_editing_reaches_the_action_reserve(self):
        visible = FakeVisibleTests()
        summary, history, _, transport = self.run_fixture(
            [READ, TEST, replace(5, 12)], visible=visible, workflow="phased", max_actions=9)

        verification = summary["workflow"]["verification"]
        self.assertEqual(verification["precheck_outcome"], "failed")
        self.assertEqual(verification["status"], "passed")
        self.assertEqual(summary["actions"], 4)
        self.assertEqual(len(transport.payloads), 3)
        self.assertEqual(history[3]["action_source"], "controller")
        self.assertEqual(history[3]["action"]["args"], TEST["args"])
        self.assertNotIn("llm", history[3])

    def test_validation_handoff_is_recoverable_after_two_rejected_actions(self):
        broad = {"tool": "search_text", "args": {"query": "Timeout"}}
        invalid_path = {"tool": "read_lines", "args": {"path": ["config.py"]}}
        summary, history, _, transport = self.run_fixture(
            [READ, TEST, replace(5, 12), broad, invalid_path, FINISH], workflow="phased")

        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["workflow"]["verification"]["status"], "passed")
        self.assertEqual(len(transport.payloads), 6)
        self.assertEqual([event["observation"].get("kind") for event in history[3:6]],
                         ["workflow", "workflow", "workflow"])
        self.assertEqual(history[6]["action_source"], "controller")
        self.assertEqual(history[6]["action"]["args"], TEST["args"])

    def test_location_threshold_only_allows_two_reads_of_known_source(self):
        search = {"tool": "search_text", "args": {"path": "config.py", "query": "return 5"}}
        misses = [{"tool": "search_text", "args": {"query": f"not-present-{index}"}}
                  for index in range(11)]
        reads = [{"tool": "read_lines", "args": {"path": "config.py", "start": line, "end": line}}
                 for line in (4, 5, 1, 2, 3)]
        summary, history, _, transport = self.run_fixture(
            [search, *misses, *reads, replace(5, 12), TEST], workflow="phased")

        self.assertEqual(summary["workflow"]["focused_reads"], 2)
        for event in history[14:17]:
            observation = event["observation"]
            self.assertEqual(observation["kind"], "workflow")
            self.assertIn("config.py", observation["error"])
            self.assertIn("编辑", observation["error"])
        self.assertEqual(summary["workflow"]["first_edit_step"], 18)
        self.assertEqual(summary["workflow"]["verification"]["status"], "passed")
        self.assertEqual(len(transport.payloads), 19)

    def test_truncated_location_request_cannot_spend_verification_reserve(self):
        def truncated_reply(payload):
            return {
                "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": payload["max_tokens"]},
            }

        policy_options = {"max_total_tokens": 70_000, "max_tokens": 6000}
        replies = [truncated_reply, READ, FINISH]
        baseline, baseline_history, _, baseline_transport = self.run_fixture(
            replies, workflow="baseline", policy_options=policy_options)
        summary, history, output, transport = self.run_fixture(
            replies, workflow="phased", policy_options=policy_options)

        self.assertEqual(baseline["status"], "completed")
        self.assertEqual(baseline_history[0]["action"]["tool"], "read_lines")
        self.assertEqual([payload["max_tokens"] for payload in baseline_transport.payloads],
                         [6000, 12_000, 6000])
        self.assertEqual([payload["max_tokens"] for payload in transport.payloads], [6000])
        self.assertEqual(summary["model_calls"], 1)
        self.assertEqual(summary["tokens"], {"prompt": 1000, "completion": 6000})
        self.assertEqual(summary["actions"], 0)
        self.assertFalse(any(event["action"]["tool"] == "read_lines" for event in history))
        self.assertIsNone(summary["workflow"]["first_edit_step"])
        self.assertEqual(summary["workflow"]["verification"]["status"], "not_run")
        self.assertEqual((output / "final.patch").read_bytes(), b"")
