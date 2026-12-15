"""Offline v8 regression tests. No external model or repository dataset."""

import json
import unittest
from unittest.mock import patch

from agent_core.agent import Action, WorkflowBudget
from agent_core.context import ReadWindow, compact_task
from agent_core.llm import LLMPolicy
from agent_core.tests import test_phased_workflow as fixtures
from agent_core.workflow import PhasedWorkflow
from mvp.toy_task import ToyTask
from runtime.session import Session


def deadline(_):
    raise TimeoutError("Model request deadline exceeded")


def malformed(_):
    return {"choices": [{"message": {"content": "not JSON"}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3}}


def read(start, end):
    return {"tool": "read_lines", "args": {"path": "config.py", "start": start, "end": end}}


def issue():
    fence = chr(96) * 3
    lines = [f"src/path.py:{i}:2: W011: " + ("x" * 75) for i in range(81)]
    lines.insert(45, "lib/other.py:8:1: E44: unique")
    return "\r\n".join(["description", "build command", fence+"shell", *lines, fence, "expected behavior"])


class ContextTests(unittest.TestCase):
    def test_only_repetitive_log_diagnostics_are_collapsed(self):
        text = issue()
        short = compact_task(text)
        self.assertLess(len(short), len(text) // 3)
        for token in ("description", "build command", "expected behavior", "src/path.py:0:",
                      "src/path.py:80:", "lib/other.py:8:1: E44: unique", "79"):
            self.assertIn(token, short)
        for original in (text.replace("shell", "python"), text[:1000], text.replace(": W011", ": misc")):
            self.assertEqual(compact_task(original), original)
        self.assertEqual(compact_task(short), short)

    def test_full_task_can_be_requested_without_changing_original_or_baseline(self):
        text = issue()
        policy = LLMPolicy(text)
        view = policy.phased_view([], compact=True, read_ranges=True, recovery=False)
        self.assertNotEqual(view.task, text)
        self.assertIn("full_task", policy._messages([], view=view)[1]["content"])
        self.assertIn(text, policy._messages([])[1]["content"])
        history = [dict(step=1, action=dict(tool="list_files"), observation={"ok": True},
                        note=policy._normalize_note({"full_task": True}))]
        self.assertEqual(policy.phased_view(history, compact=True, read_ranges=False, recovery=False).task, text)
        self.assertEqual(policy.phased_view([], compact=False, read_ranges=True, recovery=False).task, text)
        self.assertEqual(policy.task, text)

    def test_only_complete_lines_in_the_current_prompt_count(self):
        policy = LLMPolicy("task", observation_limit=700)
        data = dict(path="x.py", start=1, end=50, total_lines=50,
                    lines=[dict(line=i, text="x"*40) for i in range(1,51)])
        event = dict(step=1, action={"tool":"read_lines"}, observation=dict(ok=True, tool="read_lines", result=data))
        view = policy.phased_view([event], compact=True, read_ranges=True, recovery=False)
        last = max(view.window.lines["x.py"])
        self.assertLess(last, 50)
        self.assertEqual(view.window.missing(dict(path="x.py")), ([(last+1, 50)], 1))
        edit = dict(step=2, action=dict(tool="edit_lines"), observation=dict(ok=True, source_changes=["x.py"]))
        self.assertFalse(policy.phased_view([event, edit], compact=True, read_ranges=True,
                                            recovery=False).window.lines)
        other = dict(step=2, action=dict(tool="list_files"), observation=dict(ok=True))
        self.assertFalse(policy.phased_view([event, other, other], compact=True, read_ranges=True,
                                            recovery=True).window.lines)
        self.assertTrue(policy.phased_view([event, other, other], compact=True, read_ranges=True,
                                           recovery=False).window.lines)
        policy.observation_limit = 24
        self.assertFalse(policy.phased_view([event], compact=True, read_ranges=True, recovery=False).window.lines)

    def test_noncontiguous_coverage_does_not_invent_lines(self):
        window = ReadWindow()
        window.add(dict(path="x.py", lines=[dict(line=i) for i in (1, 4, 5, 9)], total_lines=15), 6)
        self.assertEqual(window.missing(dict(path="x.py", start=1, end=10**30)),
                         ([(2, 3), (6, 8), (10, 15)], 6))
        self.assertIsNone(window.missing(dict(path="y.py", start=4, end=5)))
        self.assertIsNone(window.missing(dict(path="x.py", start=16)))


class V8Tests(unittest.TestCase):
    setUp = fixtures.PhasedWorkflowTests.setUp
    run_fixture = fixtures.PhasedWorkflowTests.run_fixture
    fixture_with_root_test = fixtures.PhasedWorkflowTests.fixture_with_root_test

    def test_timeout_charges_one_new_decision_with_fresh_limited_context(self):
        log = self.root / "calls.jsonl"
        summary, history, _, transport = self.run_fixture(
            [read(1,1), read(2,2), read(4,5), deadline, fixtures.replace(5,12), fixtures.TEST],
            workflow="phased", policy_options=dict(max_total_tokens=480000, max_tokens=32768, log_path=log))
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["prompt_version"], "v19")
        self.assertEqual(summary["actions"], 5)
        self.assertEqual([e["step"] for e in history], [1,2,3,5,6,7])
        flow = summary["workflow"]
        self.assertEqual(flow["decision_steps"], 7)
        self.assertEqual(flow["timeouts"][0]["outcome"], "action_returned")
        self.assertEqual(flow["decisions"][4]["recent_events"], 2)
        self.assertFalse(flow["decisions"][3]["dispatched"])
        self.assertIn("上次请求超时", transport.payloads[4]["messages"][-1]["content"])
        self.assertEqual([p["max_tokens"] for p in transport.payloads],
                         [32768, 12288, 12288, 12288, 32768, 32768])
        records = [json.loads(row) for row in log.read_bytes().splitlines()]
        self.assertEqual([(r["step"],r["attempt_kind"]) for r in records],
                         [(a["step"],a["kind"]) for a in summary["model_attempts"]])
        self.assertEqual(records[4]["attempt_kind"], "timeout_recovery")
        self.assertEqual(records[3]["reserved_tokens"], 12288 + len(json.dumps(
            transport.payloads[3]["messages"], ensure_ascii=False).encode()))
        self.assertEqual(summary["unknown_reserved_tokens"], records[3]["reserved_tokens"])
        self.assertEqual(summary["tokens"], {"prompt":50, "completion":25})

    def test_corrective_request_timeout_and_no_nested_retries(self):
        for failure in (malformed, deadline):
            with self.subTest(failure=failure.__name__):
                summary, history, _, transport = self.run_fixture(
                    [fixtures.READ, malformed, deadline, failure], workflow="phased")
                self.assertEqual(summary["status"], "policy_failed")
                self.assertEqual(len(history), 1)
                self.assertEqual(len(transport.payloads), 4)
                self.assertEqual([a["kind"] for a in summary["model_attempts"]],
                                 ["initial","initial","parse","timeout_recovery"])
                self.assertEqual(summary["workflow"]["timeouts"][0]["outcome"], "failed")
                self.assertEqual(summary["unknown_reserved_tokens"],
                                 sum(a.get("reserved_tokens",0) for a in summary["model_attempts"]))

    def test_one_recovery_for_the_whole_run_and_safe_verification(self):
        source, task, target = self.fixture_with_root_test()
        task.protocol["prioritize_visible_tests"] = True
        visible = fixtures.FakeVisibleTests()
        with patch("mvp.toy_task.FIXTURE", source):
            s, history, _, transport = self.run_fixture(
                [fixtures.READ, deadline, fixtures.replace(5,12), deadline], workflow="phased",
                visible=visible, task=task)
        self.assertEqual(s["status"], "completed")
        self.assertEqual([e["action"]["tool"] for e in history],
                         ["read_lines","replace_text","run_visible_tests","finish"])
        self.assertEqual(s["workflow"]["timeouts"][-1]["fallback"], "verify")
        self.assertEqual(len(transport.payloads), 4)
        self.assertEqual([v[0] for v in visible.executions], [[target]])
        self.assertEqual(s["actions"], 3)

    def test_recovery_still_protects_cost_and_tokens(self):
        for limits in (dict(budget_usd=".06",output_price=1.2), dict(max_total_tokens=85000)):
            with self.subTest(limits=limits):
                s, _, _, transport = self.run_fixture([deadline], workflow="phased",
                    policy_options=dict(max_tokens=16384, **limits))
                self.assertEqual(s["model_calls"], 1)
                self.assertEqual(s["status"], "budget_exhausted")
                self.assertEqual(len(transport.payloads), 1)
                self.assertEqual(s["workflow"]["timeouts"][0]["outcome"], "withheld")
                self.assertEqual(s["actions"], 0)

    def test_time_and_step_reserve_checked_again_after_timeout(self):
        original = Session.workflow_budget
        for key in ("remaining_steps","remaining_actions","remaining_seconds"):
            def limit(session):
                budget = original(session)
                if session.state["action_count"] and key != "remaining_steps":
                    budget[key] = 359 if key == "remaining_seconds" else 6
                return budget
            # A request begins with room, then the adapter hits a deadline.
            expired = []
            def deferred(session):
                return limit(session) if expired else original(session)
            def expire(_):
                expired.append(True)
                deadline(_)
            with self.subTest(key=key), patch.object(Session,"workflow_budget",deferred):
                s, _, _, transport = self.run_fixture([fixtures.READ, expire], workflow="phased",
                    max_steps=8 if key == "remaining_steps" else 40)
                self.assertEqual(len(transport.payloads), 2)
                self.assertEqual(s["workflow"]["timeouts"][0]["outcome"], "insufficient_room")

    def test_disabled_and_baseline_do_not_recover(self):
        for name in ("baseline","phased"):
            task = ToyTask(toolset="repo-v2", protocol=dict(test_timeout_seconds=60,
                           phased_features=dict(timeout_recovery=False)))
            s, _, _, transport = self.run_fixture([deadline], workflow=name, task=task)
            self.assertEqual(s["status"], "policy_failed")
            self.assertEqual(len(transport.payloads), 1)
            if name == "baseline":
                self.assertEqual(s["prompt_version"], "v13")
                self.assertNotIn("workflow",s)

    def test_precheck_target_survives_failed_recovery_without_replaying_edit(self):
        visible = fixtures.FakeVisibleTests()
        s, events, _, transport = self.run_fixture(
            [fixtures.READ, fixtures.TEST, fixtures.replace(5,12), deadline, malformed],
            visible=visible, workflow="phased")
        self.assertEqual(s["status"], "completed")
        self.assertEqual(s["workflow"]["timeouts"][0]["fallback"], "verify")
        self.assertEqual(len(transport.payloads), 5)
        self.assertEqual(s["actions"], 4)
        self.assertEqual([e["action"]["tool"] for e in events],
                         ["read_lines","run_visible_tests","replace_text","run_visible_tests","finish"])
        self.assertEqual(events[1]["action"], events[3]["action"])
        self.assertEqual([t[2] for t in visible.executions], [10,10])

    def test_timeout_during_repair_keeps_same_target_and_one_retest(self):
        visible = fixtures.FakeVisibleTests()
        s, events, _, _ = self.run_fixture(
            [fixtures.READ, fixtures.replace(5,6), fixtures.TEST, deadline, fixtures.replace(6,12)],
            visible=visible, workflow="phased")
        self.assertEqual(s["status"], "completed")
        self.assertEqual(s["workflow"]["timeouts"][0]["phase"], "repair")
        self.assertEqual(len(s["workflow"]["verification"]["rounds"]),1)
        self.assertEqual(events[2]["action"],events[4]["action"])
        self.assertEqual(len(visible.executions), 2)

    def test_several_missing_ranges_are_disclosed_in_next_prompt(self):
        s, events, _, transport = self.run_fixture(
            [read(2,2),read(4,4),read(1,5),fixtures.replace(5,12),fixtures.TEST], workflow="phased")
        self.assertEqual(s["status"],"completed")
        self.assertEqual(events[2]["action"]["args"],read(1,1)["args"])
        self.assertEqual(events[2]["remaining_ranges"], [(3,3),(5,5)])
        self.assertIn("还未补读的区间", transport.payloads[3]["messages"][1]["content"])
        self.assertEqual(s["actions"],5)

    def test_disabling_read_ranges_leaves_request_intact(self):
        task = ToyTask(toolset="repo-v2", protocol=dict(test_timeout_seconds=60,
                       phased_features=dict(read_ranges=False)))
        s, events, _, _ = self.run_fixture([read(1,3),read(2,5),fixtures.replace(5,12),fixtures.TEST],
                                           task=task, workflow="phased")
        self.assertEqual(s["status"],"completed")
        self.assertEqual(events[1]["action"]["args"],read(2,5)["args"])
        self.assertNotIn("read_resolution",s["workflow"]["decisions"][1])

    def test_partial_overlap_and_edited_file_refresh(self):
        s, history, _, transport = self.run_fixture([read(1,3), read(2,5), read(1,5), fixtures.replace(5,12),
                                                     read(4,5), fixtures.TEST], workflow="phased")
        self.assertEqual(s["status"], "completed")
        self.assertEqual(history[1]["action"]["args"], read(4,5)["args"])
        self.assertEqual(s["workflow"]["decisions"][1]["requested_args"], read(2,5)["args"])
        self.assertEqual(s["workflow"]["decisions"][2]["category"], "read_reused")
        self.assertIn("1-3",transport.payloads[1]["messages"][-1]["content"])
        self.assertEqual(history[4]["observation"]["result"]["lines"][-1]["text"].strip(),"return 12")
        self.assertEqual(s["actions"], 5)

    def test_direct_single_published_target_and_same_retest(self):
        source, task, target = self.fixture_with_root_test()
        task.protocol["prioritize_visible_tests"] = True
        visible = fixtures.FakeVisibleTests()
        with patch("mvp.toy_task.FIXTURE", source):
            s, events, _, transport = self.run_fixture(
                [fixtures.READ, fixtures.replace(5,6), fixtures.TEST, fixtures.replace(6,12)],
                task=task, visible=visible, workflow="phased")
        self.assertEqual(s["status"],"completed")
        check = s["workflow"]["decisions"][2]
        self.assertTrue(check["direct_verify"])
        self.assertEqual(check["requested_args"], fixtures.TEST["args"])
        self.assertEqual(events[2]["action_source"], "controller")
        self.assertIn("llm", events[2])
        self.assertEqual(s["workflow"]["verification"]["prioritized_test_step"], 3)
        self.assertEqual([v[0] for v in visible.executions], [[target],[target]])
        self.assertEqual(events[2]["action"], events[4]["action"])
        self.assertEqual(len(transport.payloads), 4)

    def test_review_and_multiple_targets_cannot_be_bypassed(self):
        budget = WorkflowBudget(10,10,600,60)
        flow = PhasedWorkflow(bool,480000,120,is_readable_file=bool,is_readable_path=bool,
                              visible_test_targets=["t.py::test_a","t.py::test_b"],
                              prioritize_visible_tests=True)
        request = Action("run_visible_tests", dict(paths=["t.py"]))
        flow.phase, flow.revision = "verify", 1
        self.assertIsNone(flow.direct_test(request,budget,{}))
        flow.visible_test_targets = ("t.py::test_a",)
        flow.phase = "review"
        self.assertIsNone(flow.direct_test(request,budget,{}))
        flow.phase = "verify"
        self.assertIsNone(flow.direct_test(request, WorkflowBudget(10,10,59,60),{}))
