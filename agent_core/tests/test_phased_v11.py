"""Public observations only. No task identifiers, external services or real repositories."""

from copy import deepcopy
from dataclasses import replace
import re
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.diagnostics import parameter_group
from agent_core.repair import adds_missing_method, consumer_review, dispatch_query, paired_rules
from agent_core.tests.test_phased_v7 import BUDGET, NODE, TEST, changed, failure, workflow
from contracts.public_cases import exception_trace


ASSERT = "AssertionError: extra entry assert 2 == 1"
ERROR = "AttributeError: 'Tree' object has no attribute 'value'"


def group(text=ASSERT):
    data = failure(text, collected=2, junit_case_records=2, failed=2)
    item, = data["failure_cases"]
    data["failure_cases"] = [dict(deepcopy(item), name=item["name"] + "[" + p + "]")
                             for p in ("root/", "./root/")]
    return data


def mixed():
    data = group("assert Node(Box()) == Box()")
    case = failure(ERROR)["failure_cases"][0]
    case["name"] = "test_module.test_render[compare]"
    data["failure_cases"][1] = case
    data["stdout"] = (
        "=== FAILURES ===\n___ test_render[root/] ___\n"
        "tests/test_output.py:6: in test_render\nE   assert Node(Box()) == Box()\n"
        "___ test_render[compare] ___\ntests/test_output.py:8: in test_render\n"
        "    assert f(obj)\nlib/core.py:50: in f\n    return obj.value()\nE   " + ERROR + "\n"
        "=== short test summary info ===\n")
    return data


def run_test(flow, step, data, budget=BUDGET):
    flow.observe(TEST, dict(ok=True, result=data), step, budget)


class GroupRepairTests(unittest.TestCase):
    def prepared(self, features=None, middle=None, site=70):
        flow = workflow(behavior_target=NODE, features=features)
        run_test(flow, 1, group())
        flow.phase = "edit"
        changed(flow, 2)
        flow.phase = "verify"
        run_test(flow, 3, middle or group(ERROR))
        changed(flow, 4, dict(start=site, end=site, delta=0))
        return flow

    def test_return_to_group_consumes_one_read_then_retests_same_target(self):
        middle = group(ERROR)
        for case in middle["failure_cases"]:
            case.update(clipped=True, message="abbreviated")
            case["diagnostic"]["body"] = None
        flow = self.prepared(middle=middle)
        data = group()
        data["failure_cases"].reverse()
        run_test(flow, 5, data)
        first, second = flow.rounds
        self.assertTrue(first["restored_group"])
        self.assertEqual(second["reason"], "restored_group")
        read = flow.before_step(6, BUDGET, 0)
        self.assertEqual(read.args, dict(path="core.py", start=30, end=90))
        flow.observe(read, dict(ok=True, result=dict(path="core.py", lines=[
            dict(line=70, text="    return match(p)")])), 6, BUDGET)
        self.assertEqual(second["inspections"]["source"], 1)
        self.assertNotIn("read_lines", flow.prompt_tools(BUDGET, 0))
        self.assertIn("末尾分隔符", flow.guidance(BUDGET, 0))
        self.assertIsNone(flow.before_step(7, BUDGET, 0))
        changed(flow, 7)
        self.assertEqual(flow.before_step(8, BUDGET, 0).args, TEST.args)
        run_test(flow, 8, group())
        self.assertEqual(len(flow.rounds), 2)
        self.assertEqual(second["stop"], "round_limit")

    def test_require_complete_uniform_parameter_group(self):
        for args in (dict(clipped=True), dict(name="unrelated.test_case[x]"),
                     dict(name="test_module.test_render[root/]")):
            data = group()
            data["failure_cases"][1].update(args)
            self.assertIsNone(parameter_group(data))
        for args in (dict(complete=False), dict(exception="TypeError: other"), dict(warnings=["w"])):
            data = group(ERROR)
            data["failure_cases"][1]["diagnostic"].update(args)
            self.assertIsNone(parameter_group(data))
        self.assertIsNone(parameter_group(mixed()))
        self.assertIsNone(parameter_group(failure(ASSERT)))

    def test_case_identity_timeout_diagnosis_and_change_site(self):
        for override in (dict(case_set_sha256="changed"), dict(timeout_seconds=59),
                         dict(command=["pytest", "--junitxml=x", "else.py"]), dict(skipped=1),
                         dict(junit_case_records=1), dict(command=[])):
            flow = self.prepared()
            run_test(flow, 5, dict(group(), **override))
            self.assertEqual(len(flow.rounds), 1)
        for flow in (self.prepared(features={"group_repair": False}), self.prepared(site=None),
                     self.prepared(middle=dict(group(ERROR), case_set_sha256="changed"))):
            run_test(flow, 5, group())
            self.assertEqual(len(flow.rounds), 1)
        flow = self.prepared()
        run_test(flow, 5, group(ASSERT + " more"))
        self.assertEqual(len(flow.rounds), 1)
        flow = self.prepared()
        flow.is_readable_file = lambda _: False
        run_test(flow, 5, group())
        self.assertEqual(len(flow.rounds), 1)

    def test_renewal_respects_reserves(self):
        for kw in (dict(remaining_steps=2), dict(remaining_actions=2), dict(remaining_seconds=179)):
            flow = self.prepared()
            run_test(flow, 5, group(), replace(BUDGET, **kw))
            self.assertTrue(flow.stop_reason)
            self.assertEqual(len(flow.rounds), 1)

        def deny(_):
            raise PolicyBudgetExceeded("reserve")

        flow = self.prepared()
        flow.check_reserve = deny
        run_test(flow, 5, group())
        self.assertTrue(flow.stop_reason)
        self.assertEqual(len(flow.rounds), 1)


class ConsumerReviewTests(unittest.TestCase):
    def prepared(self, **features):
        flow = workflow(behavior_target=NODE, features=features)
        run_test(flow, 1, mixed())
        return flow

    def observed(self):
        flow = self.prepared()
        read = flow.before_step(2, BUDGET, 0)
        self.assertEqual(read.args, dict(path="lib/core.py", start=30, end=80))
        flow.observe(read, dict(ok=True, result=dict(path="lib/core.py",
                     lines=[dict(line=50, text="    return obj.value()")])), 2, BUDGET)
        self.assertIn("obj.value()", flow.guidance(BUDGET, 0))
        return flow

    def test_single_and_mixed_trace_protocols_are_distinct(self):
        data = mixed()
        self.assertIsNone(exception_trace(data, NODE))
        trace = exception_trace(data, NODE, mixed=True)
        self.assertEqual(trace["frames"], [dict(path="lib/core.py", line=50, function="f")])
        self.assertIsNone(consumer_review(data, NODE, lambda _: False))
        self.assertIsNone(consumer_review(data, "other.py::test_render", bool))
        for old, new in (("[compare]", "[root/]"), ("[root/]", "[bad]"), ("in test_render", "in other"),
                         ("lib/core.py", "../other.py"), (ERROR, "TypeError: unrelated"),
                         ("=== FAILURES ===", "=== FAILURES ===\n=== FAILURES ===")):
            invalid = dict(data, stdout=data["stdout"].replace(old, new))
            self.assertIsNone(consumer_review(invalid, NODE, bool))
        self.assertIsNone(consumer_review(dict(data, truncated=True), NODE, bool))
        data["failure_cases"][0]["clipped"] = True
        self.assertIsNone(consumer_review(data, NODE, bool))

    def test_dispatch_search_is_grounded_bounded_and_counted(self):
        flow = self.observed()
        path = "lib/rules/contains.py"
        lines = [dict(line=1, text="@dispatch(Node, Box)")]
        self.assertIsNone(dispatch_query(flow.consumer, "top.py", lines))
        self.assertIsNone(dispatch_query(flow.consumer, path, [dict(line=1, text="# @dispatch(X)")]))
        flow.observe(Action("read_lines", dict(path=path)), dict(ok=True, result=dict(
            path=path, lines=lines)), 3, BUDGET)
        query = flow.before_step(4, BUDGET, 0)
        self.assertEqual(query.tool, "search_regex")
        self.assertEqual(query.args["path"], "lib/rules")
        self.assertRegex("@dispatch(Box, Node)", re.compile(query.args["pattern"]))
        self.assertNotRegex("@dispatch(X, Node)", re.compile(query.args["pattern"]))
        flow.observe(query, dict(ok=True, result=dict(matches=[
            dict(path="lib/rules/check.py", line=3), dict(path="tests/test_output.py", line=9)])), 4, BUDGET)
        self.assertEqual(flow.location_actions, 4)
        self.assertEqual(flow.consumer["rules"], ["lib/rules/check.py:3"])
        self.assertIsNone(flow.before_step(5, BUDGET, 0))

    def test_no_evidence_no_gate_and_no_extra_read_under_pressure(self):
        self.assertIsNone(self.prepared(consumer_review=False).before_step(2, BUDGET, 0))
        self.assertIsNone(self.prepared().before_step(2, BUDGET, 100000))
        self.assertIsNone(self.prepared().before_step(2, replace(BUDGET, remaining_actions=8), 0))
        flow = self.prepared()
        read = flow.before_step(2, BUDGET, 0)
        flow.observe(read, dict(ok=True, result=dict(path="lib/core.py", lines=[
            dict(line=50, text="return obj.other()")])), 2, BUDGET)
        self.assertFalse(flow.consumer["read_ok"])
        self.assertIsNone(flow.before_step(3, BUDGET, 0))
        risky = Action("replace_text", dict(path="lib/data.py", old="pass", new="def value(self): pass"))
        self.assertIsNone(flow.reject(risky, [], 6, BUDGET, 0))

    def test_only_one_close_pair_receives_a_bounded_controller_read(self):
        flow = self.observed()
        path = "lib/rules/other.py"
        flow.observe(Action("read_lines", dict(path=path)), dict(ok=True, result=dict(
            path=path, lines=[dict(line=1, text="@dispatch(ABC, XYZ)")])), 3, BUDGET)
        query = flow.before_step(4, BUDGET, 0)
        same = [dict(path="lib/rules/a.py", line=line, text=f"@dispatch({t}, {t})")
                for t, line in (("Box", 31), ("Node", 45))]
        more = [dict(row, path="lib/rules/b.py") for row in same]
        for result in (dict(matches=same, truncated=True), dict(matches=same+more),
                       dict(matches=[same[0], dict(same[1], line=100)]),
                       dict(matches=same + [dict(same[0], text="@dispatch(Node, Box)")])):
            self.assertIsNone(paired_rules(flow.consumer, result, bool))
        flow.observe(query, dict(ok=True, result=dict(matches=same)), 4, BUDGET)
        read = flow.before_step(5, BUDGET, 0)
        self.assertEqual(read.args, dict(path="lib/rules/a.py", start=21, end=65))
        flow.observe(read, dict(ok=True, result=dict(path=read.args["path"],
                     lines=[dict(line=32, text="def compare(a, b):")])), 5, BUDGET)
        self.assertIn("compare", flow.guidance(BUDGET, 0))
        self.assertIsNone(flow.before_step(6, BUDGET, 0))

    def test_cross_file_interface_change_is_challenged_once(self):
        flow = self.observed()
        change = Action("replace_text", dict(path="lib/data.py", old="pass", new="    def value(self): pass"))
        self.assertIn("同名方法", flow.reject(change, [], 6, BUDGET, 0))
        self.assertEqual(flow.revision, 0)
        self.assertIsNone(flow.reject(change, [], 6, BUDGET, 0))
        self.assertEqual(len(flow.blocked_edits), 1)
        self.assertTrue(adds_missing_method(Action("apply_patch", dict(
            patch="+++ b/lib/data.py\n@@ -1 +1 @@\n+    def value(self): pass")), flow.consumer))
        for kw in (dict(path="lib/core.py"), dict(old="def value(self): pass"), dict(new="def value2(): pass")):
            self.assertFalse(adds_missing_method(Action("replace_text", dict(change.args, **kw)), flow.consumer))

    def test_blind_resubmission_needs_new_related_source_evidence(self):
        flow = self.observed()
        flow.consumer.update(handlers=["compare"], pair=dict(path="lib/rules/compare.py"))
        change = Action("replace_text", dict(path="lib/data.py", old="pass", new="    def value(self): pass"))
        self.assertIn("专用分派", flow.reject(change, [], 6, BUDGET, 0))
        for step, (path, line, ok) in enumerate([
                ("lib/core.py", 50, True), ("lib/data.py", 3, False), ("lib/other.py", 3, True)], 3):
            flow.observe(Action("read_lines", dict(path=path)), dict(ok=ok, result=dict(
                path=path, lines=[dict(line=line, text="    return obj.value()")])), step, BUDGET)
            self.assertIn("原样重发", flow.reject(change, [], 6, BUDGET, 0))
            self.assertEqual(flow.blocked_edits[-1]["reason"], "unchanged_method")
        self.assertEqual(flow.revision, 0)
        read = Action("read_lines", dict(path="lib/core.py"))
        flow.observe(read, dict(ok=True, result=dict(path="lib/core.py",
                     lines=[dict(line=51, text="    return fallback(obj)")])), 6, BUDGET)
        self.assertEqual(flow.consumer["new_evidence_step"], 6)
        self.assertIsNone(flow.reject(change, [], 6, BUDGET, 0))

    def test_different_edit_after_challenge_can_proceed(self):
        flow = self.observed()
        flow.consumer.update(handlers=["compare"], pair=dict(path="lib/rules/compare.py"))
        change = Action("replace_text", dict(path="lib/data.py", old="pass", new="    def value(self): pass"))
        self.assertTrue(flow.reject(change, [], 6, BUDGET, 0))
        fix = Action("replace_text", dict(path="lib/core.py", old="obj.value()", new="compare(obj)"))
        self.assertIsNone(flow.reject(fix, [], 6, BUDGET, 0))
        changed(flow, 4)
        self.assertIsNone(flow.reject(change, [], 6, BUDGET, 0))

    def test_patch_feedback_preserves_repair_error_limit(self):
        flow = self.observed()
        bad = Action("apply_patch", dict(patch="--- a/lib/data.py\n+++ b/lib/data.py\n@@\n+pass"))
        combined = flow.reject(Action("apply_patch", dict(bad.args, note={})), [], 6, BUDGET, 0)
        self.assertIn("note", combined)
        self.assertIn("行号", combined)
        self.assertIn("行号", flow.reject(bad, [], 6, BUDGET, 0))
        self.assertEqual(flow.phase, "locate")
        flow.phase = "repair"
        flow.reject(bad, [], 6, BUDGET, 0)
        self.assertFalse(flow.stop_reason)
        flow.reject(bad, [], 6, BUDGET, 0)
        self.assertTrue(flow.stop_reason)
