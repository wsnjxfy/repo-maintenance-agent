"""Use synthetic observed source and public failures only."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.return_flow import registry_risk
from agent_core.tests.test_phased_v7 import BUDGET, TEST
from agent_core.tests.test_phased_v12 import SITE, observe
from agent_core.tests.test_phased_v15 import ready, lines


ORIGIN = "        obj = data.left - data.right"
GUARD = """        if isinstance(data.left, Tree) and isinstance(data.right, Tree):
            if certain:
                return known
            return data
"""
CHANGE = dict(start=47, end=46, delta=4, findings=[], truncated=False)


def insert(flow, guard=GUARD, old=ORIGIN, ok=True, **info):
    flow.phase = "edit"
    edit = Action("replace_text", dict(path=SITE, old=old, new=guard+old))
    flow.observe(edit, dict(ok=ok, source_changes=[SITE], python_review={SITE: dict(CHANGE, **info)}), 8, BUDGET)
    return flow


def review(flow):
    flow.steps_used = 10
    flow.reject(TEST, [], 6, BUDGET, 0)
    return flow


class ReturnedValueTests(unittest.TestCase):
    def test_move_only_unchanged_suffix(self):
        flow = insert(ready())
        self.assertNotIn(SITE, flow.source_lines)
        hit = flow.summary()["return_check"]
        self.assertEqual((hit["return_line"], hit["caller"], hit["caller_use"]), (50,174,175))
        self.assertNotIn("super", str(hit))
        self.assertIn("内层提前返回", flow.guidance(BUDGET, 0))

    def test_no_invention_from_unread_prefix(self):
        flow = ready()
        del flow.source_lines[SITE][47]
        self.assertIsNone(insert(flow).return_check)
        self.assertIsNone(insert(ready(), old="        obj = x - y").return_check)

    def test_decline_if_coordinates_disagree(self):
        for info in (dict(start=42), dict(end=47), dict(delta=2), dict(truncated=True),
                     dict(findings=[dict(kind="syntax")]), dict(ok=False)):
            self.assertIsNone(insert(ready(), **info).return_check)

    def test_requires_matching_return_and_both_operands(self):
        for replacement in ("return True", "return other", "return normalize(data)", "raise ValueError"):
            self.assertIsNone(insert(ready(), guard=GUARD.replace("return data", replacement)).return_check)
        for altered in ("peer.right", "data.middle", "data.left"):
            self.assertIsNone(insert(ready(), guard=GUARD.replace("data.right", altered)).return_check)

    def test_rebound_receiver_is_ambiguous(self):
        self.assertIsNone(insert(ready(), guard=GUARD.replace("return known", "data = known")).return_check)

    def test_no_confirmation_without_caller(self):
        self.assertIsNone(insert(ready(caller="")).return_check)
        self.assertIsNone(insert(ready(caller="    def f(self, data):\n        return data")).return_check)

    def test_review_anchored_on_new_coordinates(self):
        flow = review(insert(ready()))
        self.assertEqual(flow.review_kind, "returned")
        self.assertEqual(flow.phase, "review")
        self.assertIn("super().f(data)", flow.guidance(BUDGET, 0))
        self.assertIn("175", flow.guidance(BUDGET, 0))
        self.assertEqual(set(flow.prompt_tools(BUDGET, 0)), {"replace_text", "edit_lines", "run_visible_tests"})

    def test_after_third_edit(self):
        flow = ready(multi_file=False)
        flow.edits = 2
        self.assertEqual(insert(flow).phase, "review")

    def test_changed_caller_invalidates_evidence(self):
        flow = insert(ready())
        flow.observe(Action("edit_lines"), dict(ok=True, source_changes=[SITE]), 9, BUDGET)
        self.assertEqual(flow.return_check["invalidated_step"], 9)
        self.assertIsNone(review(flow).review_kind)

    def test_new_conflicting_observation_or_permission(self):
        for stale in (True, False):
            flow = review(insert(ready()))
            if stale:
                observe(flow, 10, SITE, lines(174, "        other()"))
            else:
                flow.is_readable_file = lambda p: p != SITE
            self.assertEqual(flow.before_step(11, BUDGET, 0).args, TEST.args)
            self.assertTrue(flow.review_deferred)

    def test_original_target_when_declined_or_wrong_path(self):
        for request in (TEST, Action("replace_text", dict(path="other.py", old="a", new="b"))):
            flow = review(insert(ready()))
            self.assertTrue(flow.reject(request, [], 6, BUDGET, 0))
            self.assertEqual(flow.before_step(11, BUDGET, 0).args, TEST.args)

    def test_edit_once_then_verify(self):
        flow = review(insert(ready()))
        action = Action("replace_text", dict(path=SITE, old="return solve(answer)", new="return answer"))
        self.assertIsNone(flow.reject(action, [], 6, BUDGET, 0))
        flow.observe(action, dict(ok=True, source_changes=[SITE]), 11, BUDGET)
        self.assertFalse(flow.review_attempt["remaining"])
        self.assertEqual(flow.before_step(12, BUDGET, 0).args, TEST.args)

    def test_reserve_and_static_priority(self):
        for budget, used in ((replace(BUDGET, remaining_actions=6), 0), (BUDGET, 460000),
                             (replace(BUDGET, remaining_seconds=200), 0)):
            flow = review(insert(ready()))
            self.assertEqual(flow.before_step(11, budget, used).tool, "run_visible_tests")
            self.assertTrue(flow.review_deferred)
        flow = insert(ready())
        flow.review_issues["other.py"] = [{"kind": "syntax"}]
        self.assertIsNone(review(flow).review_kind)

    def test_switches(self):
        for flag in ("return_path", "outer_review", "consumer_chain", "static_review"):
            flow = review(insert(ready(**{flag: False})))
            self.assertIsNone(flow.review_kind)
            self.assertEqual(flow.phase, "verify")


TABLE = """from logic import tri_and
@dispatch(Base, Base)
def includes(x, y):
    return None

@dispatch(Box, Box)
def includes(x, y):
    return True

@dispatch(Node, Node)
def includes(x, y):
    return False
"""
PAIR = """@dispatch(Node, Box)
def forward(x, y):
    return all(y.has(v) for v in x)

@dispatch(Box, Node)
def reverse(x, y):
    return any(x.has(v) for v in y)

"""
PATH = "lib/other_rules.py"


def proposal(pair=PAIR):
    anchor = "@dispatch(Base, Base)"
    return Action("replace_text", dict(path=PATH, old=anchor, new=pair+anchor))


def inspect(table=TABLE, pair=PAIR, *, names=True, truth=True, extra=0, action=None):
    rows = dict(enumerate(table.splitlines(), 1))
    return registry_risk(action or proposal(pair), ["Node", "Box"], rows, len(rows)+extra,
                         names=names, truth=truth)


def known(**options):
    flow = ready(**options)
    flow.phase = "edit"
    observe(flow, 8, PATH, lines(1, TABLE))
    flow.source_totals[PATH] = len(TABLE.splitlines())
    return flow


class RegistryTests(unittest.TestCase):
    def test_name_and_truth_signals(self):
        result = inspect()
        self.assertEqual(result["handler"], "includes")
        self.assertEqual(result["different"], ["forward","reverse"])
        self.assertEqual(result["reductions"], ["all(has(...))","any(has(...))"])
        self.assertEqual(result["imports"], ["tri_and"])

    def test_no_risk_for_conforming_aggregation(self):
        pair = PAIR.replace("forward","includes").replace("reverse","includes")
        self.assertIsNone(inspect(pair=pair, truth=False))
        self.assertIsNone(inspect(pair=pair.replace("all(", "tri_and(").replace("any(", "tri_or(")))

    def test_requires_consistent_complete_module(self):
        for table in (TABLE.replace("includes","other",1), TABLE+"if", TABLE+TABLE,
                      TABLE.replace("Box, Box", "Box, Node")):
            self.assertIsNone(inspect(table=table))
        self.assertIsNone(inspect(extra=1))
        self.assertIsNone(inspect(table=TABLE+"#"*500))

    def test_skip_missing_reverse_and_unrelated_pair(self):
        self.assertIsNone(inspect(pair=PAIR.split("@dispatch(Box")[0]))
        self.assertIsNone(inspect(pair=PAIR.replace("Node","Other")))

    def test_no_truth_warning_without_unknown_or_with_shadowing(self):
        for table in (TABLE.replace("None","True"), TABLE+"\nall = another\n", "from module import any\n"+TABLE):
            self.assertIsNone(inspect(table=table, names=False))

    def test_line_edit_and_declared_range(self):
        action = Action("edit_lines", dict(path=PATH, start=2, end=2, new=proposal().args["new"]))
        self.assertEqual(inspect(action=action)["handler"], "includes")
        action.args["end"] = 9999
        self.assertIsNone(inspect(action=action))

    def test_share_one_hold_and_allow_resubmission(self):
        flow = known()
        hint = flow.reject(proposal(), [], 6, BUDGET, 0)
        self.assertIn("注册名", hint)
        self.assertIn("三值逻辑", hint)
        self.assertIsNone(flow.reject(proposal(), [], 6, BUDGET, 0))
        self.assertEqual(len(flow.blocked_edits), 1)

    def test_independent_switches(self):
        for names, truth in ((True, False),(False, True),(False, False)):
            flow = known(registry_review=names, truth_review=truth)
            hint = flow.reject(proposal(), [], 6, BUDGET, 0) or ""
            self.assertEqual("核对注册名" in hint, names)
            self.assertEqual("检查三值逻辑" in hint, truth)

    def test_denied_edited_and_recovery(self):
        for attr, value in (("is_readable_file",lambda p: p != PATH), ("is_editable_path",lambda p: p != PATH),
                            ("recovery_step",8), ("edited_sources",{PATH})):
            flow = known()
            setattr(flow, attr, value)
            self.assertIsNone(flow.reject(proposal(), [], 6, BUDGET, 0))
            self.assertIsNone(flow.registry_check)

    def test_quota_failure_never_blocks_write(self):
        flow = known()
        def deny(_):
            raise PolicyBudgetExceeded("limit")
        flow.check_reserve = deny
        self.assertIsNone(flow.reject(proposal(), [], 6, BUDGET, 0))
        self.assertFalse(flow.registry_check["held"])
        self.assertFalse(flow.blocked_edits)
