"""Synthetic, public-only evidence for advisory checks and the existing static review."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.repair import return_branches
from agent_core.tests.test_phased_v7 import BUDGET, TEST
from agent_core.tests.test_phased_v12 import PAIR, SITE, observe, prepared
from agent_core.tests.test_phased_v13 import RULE, repairing, replace_rule, write


SOURCE = """    def select(self, values):
        raw = values
        values = convert(values)
        if hasattr(raw, 'columns'):
            values = raw
        return self.pick(values)

    def pick(self, table):
        if not active:
            return empty(table.schema, table.shape)
        return table[active]

    def unrelated("""
MIXED = ("@dispatch(Box, Node)\ndef compare(left, right):\n"
         "    if all(isinstance(x, Atom) for x in left.items):\n"
         "        return pack(left) == right\n    return None\n")
OTHER = "lib/other.py"


def lines(source=SOURCE):
    return [dict(line=i, text=s) for i, s in enumerate(source.splitlines(), 40)]


def edited(rule=MIXED, **flags):
    flow = prepared(**flags)
    flow.phase = "edit"
    write(flow, replace_rule(rule), 6, PAIR)
    return flow


class ReturnBranchTests(unittest.TestCase):
    def test_adjacent_handoff_maps_the_parameter_and_both_exits_once(self):
        flow = repairing()
        observe(flow, 8, OTHER, lines())
        self.assertIsNone(flow.before_step(9, BUDGET, 0))
        hint = flow.guidance(BUDGET, 0)
        for term in ("核对返回分支", "49 行依赖 .schema,.shape", "50 行依赖 []", "空与非空", "table"):
            self.assertIn(term, hint)
        flow.guidance_used()
        self.assertEqual(flow.rounds[0]["return_check"]["guidance_step"], 9)
        self.assertNotIn("核对返回分支", flow.guidance(BUDGET, 0))
        self.assertEqual(flow.repair_inspections["source"], 1)

    def test_same_function_and_index_error(self):
        data = dict(execution_confirmed=True, evidence=dict(kind="exception", payload="IndexError: index"))
        source = SOURCE.split("        return self.pick")[0] + (
            "        if not ids: return empty(values.layout)\n        return values[ids]")
        self.assertEqual(return_branches(data, lines(source))["receiver"], "values")
        for error in ("NameError: name", "AssertionError: expected"):
            data["evidence"]["payload"] = error
            self.assertIsNone(return_branches(data, lines(source)))

    def test_rebinding_shadowing_missing_and_ambiguous_evidence(self):
        data = repairing().rounds[0]
        for variant in (SOURCE.replace("if not active:", "table = other\n        if not active:"),
                        SOURCE.replace("if not active:", "if skip: return table.alt\n        if not active:"),
                        SOURCE.replace("if not active:", "def nested(): return table.x\n        if not active:"),
                        SOURCE.replace("pick(values)", "pick(other)"), SOURCE.replace("pick(values)", "other(values)"),
                        SOURCE.replace("table[active]", "table["), SOURCE.replace("table[active]", "other[active]"),
                        SOURCE.replace("table[active]", "empty(table.schema, table.shape)"),
                        SOURCE.replace("hasattr(raw", "hasattr(other").replace("raw = values", "raw = other")):
            with self.subTest(source=variant):
                self.assertIsNone(return_branches(data, lines(variant)))
        self.assertIsNone(return_branches(data, lines()[:4]+lines()[5:]))
        self.assertIsNone(return_branches(dict(data, execution_confirmed=False), lines()))

    def test_explicit_restoration_without_a_type_check(self):
        data = repairing().rounds[0]
        source = SOURCE.replace("hasattr(raw, 'columns')", "preserve_format")
        self.assertEqual(return_branches(data, lines(source))["receiver"], "table")
        self.assertIsNone(return_branches(data, lines(source.replace("convert(values)", "convert(other)"))))

    def test_switch_permissions_and_stale_revision(self):
        for flag, path in ((False, OTHER), (True, "lib/unmodified.py"), (True, OTHER)):
            flow = repairing(return_branches=flag)
            observe(flow, 8, path, lines())
            self.assertEqual("return_check" in flow.rounds[0], flag and path == OTHER)
            flow.is_readable_file = lambda name: name != path
            self.assertNotIn("核对返回分支", flow.guidance(BUDGET, 0))
            flow.is_readable_file = bool
            flow.revision += 1
            self.assertNotIn("核对返回分支", flow.guidance(BUDGET, 0))

    def test_does_not_consume_retest_reserve(self):
        flow = repairing()
        observe(flow, 8, OTHER, lines())
        self.assertIsNone(flow.before_step(9, replace(BUDGET, remaining_actions=1), 0))
        self.assertTrue(flow.stop_reason)
        self.assertEqual(flow.rounds[0]["return_check"]["guidance_status"], "unreviewed")


class MixedGuidanceTests(unittest.TestCase):
    def test_comparison_and_undecided_use_one_existing_decision(self):
        flow = edited()
        check, = flow.dispatch_checks
        self.assertEqual(check["observed_returns"], ["None", "comparison"])
        self.assertIsNone(flow.before_step(7, BUDGET, 0))
        for term in ("复核新增分派", "等价表示", "先代入再判断", "先判断再代入", "未决", "结构比较"):
            self.assertIn(term, flow.guidance(BUDGET, 0))
        self.assertEqual(check["guidance_status"], "unreviewed")
        flow.guidance_used()
        self.assertEqual(check["guidance_step"], 7)
        self.assertNotIn("复核新增分派", flow.guidance(BUDGET, 0))
        self.assertFalse(flow.blocked_edits)

    def test_distinguishes_direct_booleans_from_structural_equality(self):
        flow = edited(MIXED.replace("pack(left) == right", "False"))
        self.assertEqual(flow.dispatch_checks[0]["observed_returns"], ["False", "None"])
        self.assertIn("复核新增分派", flow.guidance(BUDGET, 0))
        self.assertNotIn("结构比较", flow.guidance(BUDGET, 0))

    def test_no_hint_for_unguarded_nested_or_incomplete_rule(self):
        for rule in (RULE, RULE.replace("True", "left == right"),
                     MIXED.replace("return pack(left) == right", "log(left)").replace("return None", "return False"),
                     RULE.replace("if left.ok:", "def nested():\n        if isinstance(x, Atom): return False\n    if left.ok:"),
                     MIXED.replace("return None", "return (")):
            self.assertNotIn("复核新增分派", edited(rule).guidance(BUDGET, 0))

    def test_reedit_and_path_restrictions(self):
        for path in (SITE, PAIR):
            flow = edited()
            flow.is_editable_path = lambda name: name != path
            self.assertNotIn("复核新增分派", flow.guidance(BUDGET, 0))
            flow.is_editable_path = bool
            write(flow, Action("edit_lines", dict(path=path)), 7, path)
            self.assertEqual(flow.dispatch_checks[0]["guidance_status"], "invalidated")
            self.assertNotIn("复核新增分派", flow.guidance(BUDGET, 0))

    def test_direct_retest_leaves_an_unreviewed_record(self):
        flow = repairing()
        write(flow, replace_rule(MIXED), 8, PAIR)
        self.assertEqual(flow.before_step(9, BUDGET, 0).args, TEST.args)
        self.assertEqual(flow.dispatch_checks[0]["guidance_status"], "unreviewed")

    def test_independent_disable_and_no_consumer(self):
        flow = edited(dispatch_guidance=False)
        self.assertTrue(flow.dispatch_checks)
        self.assertNotIn("复核新增分派", flow.guidance(BUDGET, 0))
        flow = prepared()
        flow.consumer = None
        write(flow, replace_rule(MIXED), 6, PAIR)
        self.assertFalse(flow.dispatch_checks)


class ReviewScheduleTests(unittest.TestCase):
    def test_one_existing_review_or_defer_to_verification(self):
        for remaining in (2, 10):
            flow = prepared()
            flow.phase = "edit"
            issue = dict(kind="unbound_decorator_argument", detail="Widget", line=4)
            flow.observe(replace_rule(), dict(ok=True, source_changes=[PAIR],
                         python_review={PAIR: dict(findings=[issue])}), 6, BUDGET)
            self.assertTrue(flow.reject(TEST, [], 6, BUDGET, 0))
            self.assertEqual(flow.phase, "review")
            flow.before_step(7, replace(BUDGET, remaining_actions=remaining), 0)
            if remaining == 2:
                self.assertTrue(flow.review_deferred)
                self.assertIsNone(flow.review_attempt)
            else:
                self.assertIn("Widget", flow.guidance(BUDGET, 0))
                self.assertIsNone(flow.reject(replace_rule(), [], 6, BUDGET, 0))
                write(flow, replace_rule(), 7, PAIR)
                self.assertFalse(flow.review_attempt["remaining"])
            self.assertEqual(flow.phase, "verify")
