"""Exercise the advisory review with synthetic public observations."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.context import ReadWindow
from agent_core.repair import consumer_review, unresolved_rule
from agent_core.tests.test_phased_v7 import BUDGET, NODE, workflow
from agent_core.tests.test_phased_v11 import mixed, run_test


SITE = "lib/core.py"
PAIR = "lib/rules/compare.py"


def trace(parent="lib/core.py:170: in f\n"):
    data = mixed()
    data["stdout"] = data["stdout"].replace("lib/core.py:50", parent + "lib/core.py:50")
    return data


def overload(typ, n, name="compare", result="None"):
    return [dict(line=n, text=f"@dispatch({typ}, {typ}) # rule"),
            dict(line=n+1, text=f"def {name}(x, y):"),
            dict(line=n+2, text=f"    return {result}")]


def pair():
    return overload("Box", 20, result="True") + overload("Node", 24, result="False")


def observe(flow, step, path, lines):
    flow.observe(Action("read_lines", dict(path=path)), dict(ok=True, result=dict(
        path=path, lines=lines)), step, BUDGET)


def prepared(**features):
    flow = workflow(behavior_target=NODE, features=features)
    run_test(flow, 1, trace())
    read = flow.before_step(2, BUDGET, 0)
    observe(flow, 2, read.args["path"], [dict(line=50, text="    return obj.value()")])
    observe(flow, 3, "lib/rules/other.py", overload("Base", 1))
    query = flow.before_step(4, BUDGET, 0)
    hits = [dict(row, path=PAIR) for row in pair() if row["text"].startswith("@dispatch")]
    flow.observe(query, dict(ok=True, result=dict(matches=hits)), 4, BUDGET)
    read = flow.before_step(5, BUDGET, 0)
    observe(flow, 5, read.args["path"], pair()+overload("Base", 28))
    assert flow.before_step(6, BUDGET, 0) is None
    return flow


class DispatchReviewTests(unittest.TestCase):
    def test_requires_exact_immediate_unique_caller(self):
        for parent in ("", "lib/core.py:50: in f\n", "lib/alt.py:170: in f\n",
                       "lib/core.py:170: in other\n", "lib/core.py:170: in f\nlib/core.py:180: in f\n",
                       "lib/core.py:170: in f\nlib/core.py:180: in other\n"):
            self.assertNotIn("caller", consumer_review(trace(parent), NODE, bool, caller_hint=True))
        self.assertIsNone(consumer_review(trace(), NODE, lambda _: False, caller_hint=True))
        self.assertNotIn("caller", consumer_review(trace(), NODE, bool))

    def test_same_handler_both_types_and_unambiguous_none_only(self):
        review = dict(types=["Box", "Node"])
        extra = overload("Base", 28)
        self.assertEqual(unresolved_rule(review, pair()+extra),
                         dict(handler="compare", operand="Base", line=30))
        for lines in (pair(), pair()+extra[:-1], pair()[1:]+extra, pair()+extra+overload("Item", 35),
                      pair()+overload("Base", 28, name="other"),
                      pair()+overload("Base", 28, result="None if x else True"),
                      pair()+overload("Base", 28, result="False")):
            self.assertIsNone(unresolved_rule(review, lines))

    def test_independent_switches_and_no_extra_action(self):
        for a in (True, False):
            for b in (True, False):
                flow = prepared(caller_hint=a, fallback_review=b)
                hint = flow.guidance(BUDGET, 0)
                self.assertEqual("优先补读上层调用点 lib/core.py:170" in hint, a)
                self.assertEqual("检查未决分支" in hint, b)
                self.assertEqual("lib/rules/compare.py:30" in hint, b)
                self.assertEqual(flow.location_actions, 5)
                self.assertIsNone(flow.reject(Action("replace_text", dict(
                    path=PAIR, old="return None", new="return other(x)")), [], 6, BUDGET, 0))
                self.assertFalse(flow.blocked_edits)

    def test_advice_does_not_override_reserves_or_tool_availability(self):
        flow = prepared()
        for kw in (dict(remaining_steps=8), dict(remaining_actions=8), dict(remaining_seconds=200)):
            self.assertNotIn("优先补读上层调用点", flow.guidance(replace(BUDGET, **kw), 0))
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, flow.locate_tokens))
        flow.focused_reads = flow.read_limit
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, 0))
        flow.focused_reads = 0
        flow.enabled_specs = {k: v for k, v in flow.enabled_specs.items() if k != "read_lines"}
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, 0))

    def test_actual_coverage_and_context_eviction(self):
        flow = prepared()
        flow.focused = True
        rows = [dict(line=i, text="return call()") for i in [50, 169, 170]]
        observe(flow, 6, SITE, rows)
        self.assertEqual(flow.focused_reads, 1)
        self.assertEqual(flow.consumer["caller_read_step"], 6)
        self.assertEqual(flow.consumer["caller_new_lines"], 2)
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, 0))
        action = Action("read_lines", dict(path=SITE, start=169, end=170))
        flow.window = ReadWindow()
        flow.window.add(dict(path=SITE, lines=rows), 6)
        self.assertIn("当前上下文", flow.refine_read(action, {}))
        flow.window = ReadWindow()
        self.assertIsNone(flow.refine_read(action, {}))

    def test_no_stale_or_repeated_guidance(self):
        flow = prepared()
        flow.before_step(7, BUDGET, 0)
        self.assertNotIn("检查未决分支", flow.guidance(BUDGET, 0))
        flow.focused = True
        self.assertIn("检查未决分支", flow.guidance(BUDGET, 0))
        flow.observe(Action("edit_lines"), dict(ok=True, source_changes=[PAIR]), 7, BUDGET)
        self.assertNotIn("检查未决分支", flow.guidance(BUDGET, 0))
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, 0))

    def test_path_change_or_unsuccessful_read(self):
        flow = prepared()
        flow.observe(Action("read_lines", dict(path=SITE)), dict(ok=False), 6, BUDGET)
        self.assertNotIn("caller_read_step", flow.consumer)
        flow.is_readable_file = lambda p: p != SITE
        self.assertNotIn("优先补读上层调用点", flow.guidance(BUDGET, 0))
        self.assertNotIn("检查未决分支", flow.guidance(BUDGET, 0))
