"""Synthetic public observations and fake transports for phased v10."""
import json
import unittest

from agent_core.agent import Action, WorkflowBudget
from agent_core.llm import LLMPolicy
from agent_core.tests import test_phased_v7 as v7
from agent_core.tests import test_phased_workflow as f
from contracts.public_cases import changed_exception, exception_trace
from mvp.toy_task import ToyTask


def observed(kind="AttributeError", *, new=False, path="lib/formatter.py", **kw):
    error = f"{kind}: invalid output"
    extra = "core.py:43: in convert\n    result(x)\n" if new else ""
    output = ("===== FAILURES =====\n___ test_render[right] ___\n"
              "tests/test_output.py:28: in test_render\n    format(x)\n"
              f"{path}:100: in render\n    convert(x)\n{extra}E   {error}\n===== summary =====")
    data = v7.failure(error, collected=2, junit_case_records=2, passed=1, stdout=output)
    data["failure_cases"][0].update(name="tests.test_output.test_render[right]")
    return dict(data, **kw)


def evidence(flow, result, step, budget=v7.BUDGET):
    flow.observe(v7.TEST, dict(ok=True, result=result), step, budget)


def repairing(**flags):
    flow = v7.workflow(behavior_target=v7.NODE, features=flags)
    first = observed()
    first["failure_cases"].append(dict(name="tests.test_output.test_render[left]",
                                       diagnostic=dict(body="assert missing", complete=True)))
    first.update(passed=0, failed=2)
    evidence(flow, first, 1)
    flow.phase = "edit"
    v7.changed(flow, 2)
    flow.phase = "verify"
    evidence(flow, observed(), 3)
    return flow


def read(start=66, end=116, path="lib/formatter.py"):
    return Action("read_lines", dict(path=path, start=start, end=end))


class TraceTests(unittest.TestCase):
    def test_scoped_read_consumes_the_existing_source_slot(self):
        flow = repairing()
        self.assertIn("lib/formatter.py:100", flow.guidance(v7.BUDGET, 0))
        self.assertNotIn("lib/formatter.py", flow.candidates)
        for action in (read(101, 105), read(1, 200), read(path="elsewhere.py"),
                       Action("read_lines", {"path": "lib/formatter.py"}),
                       Action("search_regex", dict(pattern="convert", path="lib"))):
            self.assertTrue(flow.reject(action, [], 6, v7.BUDGET, 0))
        self.assertIsNone(flow.reject(read(), [], 6, v7.BUDGET, 0))
        flow.observe(read(), dict(ok=True, result=dict(path="lib/formatter.py",
                     lines=[dict(line=100, text="    convert(x)")])), 4, v7.BUDGET)
        self.assertEqual(flow.rounds[0]["trace_read"]["step"], 4)
        self.assertEqual(flow.rounds[0]["inspections"]["source"], 1)
        self.assertTrue(flow.reject(read(path="core.py"), [], 6, v7.BUDGET, 0))
        self.assertTrue(flow.reject(read(), [], 6, v7.BUDGET, 0))

    def test_budget_and_visibility_are_checked_again(self):
        for flag in ("is_editable_path", "is_readable_file"):
            flow = repairing()
            setattr(flow, flag, lambda name: name != "lib/formatter.py")
            self.assertTrue(flow.reject(read(), [], 6, v7.BUDGET, 0))
        flow = repairing()
        self.assertTrue(flow.reject(read(), [], 6, WorkflowBudget(2, 2, 800, 60), 0))
        self.assertTrue(repairing(trace_reads=False).reject(read(), [], 6, v7.BUDGET, 0))

    def test_parse_unambiguous_complete_trace_only(self):
        def parse(test):
            return exception_trace(test, v7.NODE)
        valid = observed(path=r"lib\formatter.py")
        self.assertEqual(parse(valid)["frames"][0]["path"], "lib/formatter.py")
        for path in ("../lib/code.py", "/root/code.py", "C:/code.py", ".git/config.py",
                     r"lib\..\code.py", "lib//code.py", "lib/code.txt"):
            self.assertIsNone(parse(observed(path=path)))
        for attrs in (dict(truncated=True), dict(skipped=1), dict(returncode=2), dict(timed_out=True),
                      dict(junit_case_records=1), dict(case_set_sha256=None), dict(stdout=None)):
            self.assertIsNone(parse(observed(**attrs)))
        for old, new in (("test_render[right]", "test_render[left]"), ("E   AttributeError", "E   ValueError"),
                         ("tests/test_output.py", "tests/other.py"), ("FAILURES", "Captured stdout"),
                         ("E   ", "----- Captured stdout -----\nE   ")):
            self.assertIsNone(parse(observed(stdout=valid["stdout"].replace(old, new))))
        valid["failure_cases"][0]["clipped"] = True
        self.assertIsNone(parse(valid))

    def test_changed_type_requires_shared_caller_and_changed_file(self):
        first = exception_trace(observed(), v7.NODE)
        second = exception_trace(observed("ValueError", new=True), v7.NODE)
        self.assertEqual(changed_exception(first, second, ["core.py"])["line"], 43)
        for attrs in (dict(kind="AttributeError"), dict(case="different"), dict(cases="different"),
                      dict(frames=second["frames"][1:])):
            self.assertIsNone(changed_exception(first, dict(second, **attrs), ["core.py"]))
        self.assertIsNone(changed_exception(first, second, ["unrelated.py"]))

    def test_retry_anchors_on_new_callee_and_keeps_original_retest(self):
        flow = repairing()
        v7.changed(flow, 4)
        evidence(flow, observed("ValueError", new=True), 5)
        self.assertEqual(flow.rounds[-1]["reason"], "partial_exception")
        self.assertEqual(flow.rounds[1]["partial"], flow.rounds[0]["partial"])
        action = flow.before_step(6, v7.BUDGET, 0)
        self.assertEqual(action.args, dict(path="core.py", start=23, end=63))
        flow.observe(action, dict(ok=True, result=dict(path="core.py",
                     lines=[dict(line=43, text="result(x)")])), 6, v7.BUDGET)
        self.assertTrue(flow.reject(read(), [], 6, v7.BUDGET, 0))
        v7.changed(flow, 7)
        self.assertEqual(flow.before_step(8, v7.BUDGET, 0).args, v7.TEST.args)
        evidence(flow, observed("ValueError", new=True), 8)
        self.assertEqual(len(flow.rounds), 2)
        self.assertEqual(flow.rounds[-1]["stop"], "round_limit")

    def test_no_retry_for_incomparable_result_or_low_headroom(self):
        for attrs in (dict(timeout_seconds=59), dict(case_set_sha256="b"), dict(errors=1),
                      dict(skipped=1), dict(command=["pytest", "--junitxml=x", "other"])):
            flow = repairing()
            v7.changed(flow, 4)
            evidence(flow, observed("ValueError", new=True, **attrs), 5)
            self.assertEqual(len(flow.rounds), 1)
        for flow, budget in [(repairing(partial_guard=False), v7.BUDGET),
                             (repairing(), WorkflowBudget(2, 2, 700, 60))]:
            v7.changed(flow, 4)
            evidence(flow, observed("ValueError", new=True), 5, budget)
            self.assertEqual(len(flow.rounds), 1)


def truncated(payload):
    return dict(choices=[dict(message=dict(content=""), finish_reason="length")],
                usage=dict(prompt_tokens=5, completion_tokens=payload["max_tokens"]))


class ReadBudgetTests(unittest.TestCase):
    setUp = f.PhasedWorkflowTests.setUp
    run_fixture = f.PhasedWorkflowTests.run_fixture

    def test_short_cap_and_single_truncation_retry_restore_full_edit_space(self):
        s, events, _, transport = self.run_fixture(
            [f.READ, truncated, f.replace(5, 12), f.TEST], workflow="phased",
            policy_options=dict(max_total_tokens=480000, max_tokens=32768))
        self.assertEqual([x["max_tokens"] for x in transport.payloads], [32768, 12288, 32768, 32768])
        self.assertEqual(s["model_attempts"][2]["kind"], "truncated")
        self.assertEqual(s["tokens"]["completion"], 12288+15)
        self.assertEqual(sum(e["action"]["tool"] == "replace_text" for e in events), 1)
        self.assertEqual(s["workflow"]["request_failures"], [])

    def test_nonmutating_menu_and_expensive_previous_read(self):
        flow = v7.workflow()
        event = dict(action=dict(tool="read_lines"), observation=dict(ok=True), llm=dict(completion_tokens=9000))
        self.assertEqual(flow.inspection_cap([event], ["read_lines", "finish"]), 2048)
        self.assertEqual(flow.inspection_cap([event], ["read_lines", "replace_text"]), 8192)
        self.assertIsNone(flow.inspection_cap([], ["read_lines"]))
        flow.focused = True
        self.assertIsNone(flow.inspection_cap([event], ["read_lines"]))
        flow.focused, flow.phase = False, "repair"
        self.assertIsNone(flow.inspection_cap([event], ["read_lines"]))

    def test_retry_rechecks_guard_and_never_uses_an_extra_slot(self):
        transport = f.FakeTransport([truncated, f.FINISH])
        policy = LLMPolicy("task", transport=transport, max_tokens=32768)
        def guard(used, estimate):
            if used:
                raise f.PolicyBudgetExceeded("no room")
        with self.assertRaises(f.PolicyBudgetExceeded):
            policy.next_action([], request_guard=guard, inspection_cap=2048)
        self.assertEqual(len(transport.payloads), 1)
        self.assertEqual(policy.total_tokens, 2053)

    def test_switch_and_original_request_cap(self):
        for enabled, cap in ((False, 32768), (True, 1024)):
            task = ToyTask(toolset="repo-v2", protocol=dict(phased_features=dict(read_budget=enabled)))
            _, _, _, transport = self.run_fixture([f.READ, f.FINISH], task=task, workflow="phased",
                                                  policy_options=dict(max_tokens=cap))
            self.assertEqual([p["max_tokens"] for p in transport.payloads], [cap, cap])

    def test_compact_notes_keep_findings_and_latest_plan(self):
        history = [dict(step=i, note=dict(finding=f"F{i}", next=f"plan{i}", relevance=f"R{i}"))
                   for i in range(1, 4)]
        p = LLMPolicy("task")
        text = p._notes_text(history, compact_prompt=True)
        self.assertTrue(all(f"F{i}" in text for i in range(1,4)))
        self.assertIn("plan3", text)
        self.assertNotIn("plan2", text)
        self.assertIn("plan2", p._notes_text(history))
        self.assertIn("plan2", json.dumps(history))
