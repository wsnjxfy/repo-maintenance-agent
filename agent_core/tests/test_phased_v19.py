"""Synthetic, public-only observations for revision and review boundaries."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.indexing import index_method, method_read, method_search
from agent_core.revision import postimage
from agent_core.tests.test_phased_v7 import BUDGET, NODE, TEST, changed, failure, workflow
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE, PAIR
from agent_core.tests.test_phased_v15 import ready, example


HELPER = """def combine(x, y):
    if not isinstance(x, Known):
        return None
    return x.check(y)
"""
DIRECT = "both([x.check(y), y.check(x)])"


def dispatch_edit(flow, direct="", complete=True, touch_caller=False, delta=0):
    flow.phase = "edit"
    rows = flow.source_lines[PAIR]
    flow.source_totals[PAIR] = 30
    for i in range(1, 31):
        rows.setdefault(i, "")
    if not complete:
        rows.pop(2)
    body = "" if direct else HELPER
    for args in ("Node, Box", "Box, Node"):
        body += (f"@dispatch({args})\ndef compare(x, y):\n"
                 f"    return {direct or 'combine(x, y)'}\n")
    additions = body.splitlines()
    extra = SITE if touch_caller else "lib/other.py"
    patch = (f"--- a/{PAIR}\n+++ b/{PAIR}\n@@ -30,1 +30,{1+len(additions)} @@\n"
             "     return None\n" + "".join("+"+row+"\n" for row in additions) +
             f"--- a/{extra}\n+++ b/{extra}\n@@ -1,1 +1,1 @@\n-a\n+b\n")
    review = dict(start=31, end=30, delta=len(additions)+delta, findings=[], truncated=False)
    flow.observe(Action("apply_patch", dict(patch=patch)), dict(ok=True, source_changes=[PAIR, extra],
                 python_review={PAIR: review}), 8, BUDGET)
    return flow


def replace_call(flow, old="x.check(y)", new="x.test(y)", line=34):
    review = dict(start=line, end=line, delta=0, findings=[], truncated=False)
    flow.observe(Action("replace_text", dict(path=PAIR, old=old, new=new)),
                 dict(ok=True, source_changes=[PAIR], python_review={PAIR: review}), 9, BUDGET)


def verify(flow):
    flow.steps_used = 10
    flow.reject(TEST, [], 6, BUDGET, 0)
    return flow


class RevisionTests(unittest.TestCase):
    def test_multi_file_helper_and_follow_up(self):
        flow = dispatch_edit(ready())
        self.assertEqual(flow.dispatch_history[0]["helper"]["name"], "combine")
        self.assertNotIn(PAIR, flow.source_lines)
        replace_call(flow)
        self.assertEqual(flow.dispatch_history[0]["invalidated_step"], 9)
        self.assertEqual(flow.dispatch_history[1]["first_step"], 8)
        self.assertIn("重新核实双向分派", flow.guidance(BUDGET, 0))
        self.assertNotIn("x.test(y)", str(flow.summary()["dispatch_history"]))

    def test_partial_or_mismatched_review(self):
        for opts in (dict(complete=False), dict(touch_caller=True), dict(delta=1)):
            self.assertFalse(dispatch_edit(ready(), **opts).dispatch_history)

    def test_ambiguous_replacement_is_stale(self):
        flow = dispatch_edit(ready())
        replace_call(flow, old="compare", new="other")
        self.assertEqual(verify(flow).phase, "verify")

    def test_removing_unresolved_return_drops_risk(self):
        flow = dispatch_edit(ready())
        replace_call(flow, old="        return None", new="        return False", line=33)
        self.assertIsNone(flow._current_dispatch_risk())

    def test_reciprocal_not_just_any_expression(self):
        self.assertEqual(dispatch_edit(ready(), DIRECT).dispatch_history[0]["reciprocal"], "check")
        for alt in ("x.check(y)", "y.test(x)", "y.check(z)"):
            self.assertFalse(dispatch_edit(ready(), DIRECT.replace("y.check(x)", alt)).dispatch_history)

    def test_reciprocal_at_batch_boundary(self):
        flow = ready()
        flow.edits = flow.edit_limit - 1
        dispatch_edit(flow, DIRECT)
        self.assertEqual(flow.phase, "review")
        self.assertEqual(list(flow.review_issues), [SITE])
        self.assertIn("上层未决路径复核", flow.guidance(BUDGET, 0))

    def test_switches(self):
        for flag in ("caller_review", "dispatch_delta", "static_review", "consumer_chain"):
            flow = verify(dispatch_edit(ready(**{flag: False})))
            self.assertEqual(flow.phase, "verify")

    def test_review_uses_original_target_on_decline(self):
        flow = verify(dispatch_edit(ready()))
        self.assertEqual(flow.review_kind, "caller")
        self.assertTrue(flow.reject(TEST, [], 6, BUDGET, 0))
        self.assertEqual(flow.before_step(11, BUDGET, 0).args, TEST.args)

    def test_lost_permission_or_stale_outer(self):
        for stale in (False, True):
            flow = verify(dispatch_edit(ready()))
            if stale:
                flow.source_lines[SITE].pop(170)
            else:
                flow.is_readable_file = lambda p: p != PAIR
            self.assertEqual(flow.before_step(11, BUDGET, 0).args, TEST.args)
            self.assertTrue(flow.review_deferred)

    def test_budget_and_static_priority(self):
        flow = dispatch_edit(ready())
        flow.review_issues["lib/x.py"] = [{"kind": "syntax"}]
        self.assertIsNone(verify(flow).review_kind)
        for budget, used in ((replace(BUDGET, remaining_actions=4), 0), (BUDGET, 470000)):
            flow = verify(dispatch_edit(ready()))
            self.assertEqual(flow.before_step(11, budget, used).tool, "run_visible_tests")

    def test_accept_only_caller_once(self):
        flow = verify(dispatch_edit(ready()))
        action = Action("replace_text", dict(path=SITE, old="answer", new="result"))
        self.assertIsNone(flow.reject(action, [], 6, BUDGET, 0))
        flow.observe(action, dict(ok=True, source_changes=[SITE]), 11, BUDGET)
        self.assertIsNone(flow._current_dispatch_risk())
        self.assertEqual(flow.phase, "verify")
        self.assertFalse(flow.review_attempt["remaining"])

    def test_interval_and_truncation(self):
        action = Action("edit_lines", dict(path=PAIR, start=2, end=2, new="z\nb"))
        info = dict(start=2, end=1, delta=1, truncated=False)
        self.assertEqual(postimage(action, PAIR, ["a", "b"], info), ["a", "z", "b"])
        for change in (dict(start=1), dict(delta=0), dict(truncated=True), dict(findings=[{}])):
            self.assertIsNone(postimage(action, PAIR, ["a", "b"], dict(info, **change)))


SAMPLE = """def test_render():
    item = Reader(2).configure()
    expected = values[:, item.indices()]"""
SCOPE = dict(path="lib/core", symbol="Reader")
DEFINITION = dict(definitions=[dict(path="lib/core/read.py", kind="class")], definition_count=1)
HIT = dict(path="lib/core/mixin.py", line=50, text="    def indices(self):")


class IndexTests(unittest.TestCase):
    def test_complete_example_and_scope(self):
        index = index_method(example(SAMPLE))
        self.assertEqual(index, ("Reader", "indices"))
        query = method_search(index, SCOPE, DEFINITION, bool)
        self.assertEqual(query.args["path"], "lib/core")
        request = method_read(query, dict(matches=[HIT], total=1), bool)
        self.assertEqual(request.args, dict(path=HIT["path"], start=40, end=140))

    def test_rebinding_or_partial_example(self):
        for record in (example(SAMPLE, truncated=True), example(SAMPLE, total_lines=7),
                       example(SAMPLE+"\n    item = Other()"), example(SAMPLE+"\n    del item"),
                       example(SAMPLE.replace("[:, item.indices()]", ".subset(item.indices())"))):
            self.assertIsNone(index_method(record))

    def test_unknown_scope_denied_or_ambiguous(self):
        index = index_method(example(SAMPLE))
        for args in (dict(SCOPE, path="."), dict(SCOPE, symbol="Other"), dict(SCOPE, path="lib/other")):
            self.assertIsNone(method_search(index, args, DEFINITION, bool))
        self.assertIsNone(method_search(index, SCOPE, dict(DEFINITION, definition_count=2), bool))
        query = method_search(index, SCOPE, DEFINITION, bool)
        for change in (dict(total=2), dict(truncated=True), dict(matches=[dict(HIT, path="wrong.py")])):
            self.assertIsNone(method_read(query, dict(dict(matches=[HIT], total=1), **change), bool))
        self.assertIsNone(method_read(query, dict(matches=[HIT], total=1), lambda p: False))

    def prepared(self, **features):
        flow = workflow(behavior_target=NODE, features=features)
        run_test(flow, 1, failure("AssertionError: x", collected=2, passed=1, junit_case_records=2))
        flow.last_request_estimate = 10000
        flow.observe(Action("read_lines", dict(path=example()["path"])), dict(ok=True, result=example(SAMPLE)), 2, BUDGET)
        flow.observe(Action("find_symbol", SCOPE), dict(ok=True, result=DEFINITION), 3, BUDGET)
        return flow

    def test_count_actions_and_confirm_fresh_line(self):
        flow = self.prepared()
        query = flow.before_step(4, BUDGET, 0)
        flow.observe(query, dict(ok=True, result=dict(matches=[HIT], total=1)), 4, BUDGET)
        request = flow.before_step(5, BUDGET, 0)
        result = dict(path=HIT["path"], lines=[dict(line=50, text=HIT["text"])])
        flow.observe(request, dict(ok=True, result=result), 5, BUDGET)
        self.assertEqual(flow.location_actions, 5)
        self.assertIn("公开索引方法", flow.guidance(BUDGET, 0))
        self.assertIsNone(flow.before_step(6, BUDGET, 0))

    def test_cannot_spend_reserve(self):
        self.assertIsNone(self.prepared(method_origin=False).before_step(4, BUDGET, 0))
        self.assertIsNone(self.prepared().before_step(4, replace(BUDGET, remaining_actions=7), 0))
        self.assertIsNone(self.prepared(multi_file=False).before_step(4, BUDGET, 100000))


def after_repair(line=5, prior=False, **features):
    flow = workflow(features=features)
    run_test(flow, 1, failure("AssertionError: bad input"))
    flow.phase = "edit"
    changed(flow, 2)
    flow.phase = "verify"
    run_test(flow, 3, failure("AssertionError: still bad"))
    if prior:
        flow.review_attempt = {"step": 2}
    action = Action("replace_text", dict(path="core.py", old="result", new="source.wrap(arr.array(data))"))
    findings = [dict(kind="unbound_attribute_root", line=line, detail="arr")]
    review = dict(start=5, end=5, delta=0, findings=findings, truncated=False)
    flow.observe(action, dict(ok=True, source_changes=["core.py"], python_review={"core.py": review}), 4, BUDGET)
    return flow


class NameReviewTests(unittest.TestCase):
    def test_scope_and_other_alias(self):
        flow = after_repair()
        self.assertEqual(flow.phase, "review")
        self.assertEqual(flow.review_kind, "repair_names")
        self.assertIn("source", flow.guidance(BUDGET, 0))
        self.assertIn("arr", flow.guidance(BUDGET, 0))

    def test_prior_review_or_unrelated_name(self):
        for opts in (dict(prior=True), dict(line=2), dict(repair_names=False), dict(static_review=False)):
            self.assertEqual(after_repair(**opts).phase, "retest")

    def test_wrong_path_does_not_redirect_target(self):
        flow = after_repair()
        action = Action("replace_text", dict(path="wrong.py", old="x", new="y"))
        self.assertTrue(flow.reject(action, [], 6, BUDGET, 0))
        self.assertEqual(flow.phase, "retest")
        self.assertEqual(flow.before_step(6, BUDGET, 0).args, TEST.args)

    def test_retest_once_after_accepted_edit(self):
        flow = after_repair()
        action = Action("replace_text", dict(path="core.py", old="x", new="y"))
        self.assertIsNone(flow.reject(action, [], 6, BUDGET, 0))
        flow.observe(action, dict(ok=True, source_changes=["core.py"]), 5, BUDGET)
        self.assertEqual(flow.phase, "retest")
        self.assertEqual(len(flow.rounds), 1)
        self.assertEqual(flow.rounds[0]["revision"], 3)
        self.assertEqual(flow.before_step(6, BUDGET, 0).args, TEST.args)

    def test_reserve_denied_preserves_original_test(self):
        flow = after_repair()
        def deny(_):
            raise PolicyBudgetExceeded("limit")
        flow.check_reserve = deny
        self.assertEqual(flow.before_step(5, BUDGET, 0).args, TEST.args)
        self.assertTrue(flow.review_deferred)
        self.assertEqual(flow.phase, "retest")

    def test_interrupted_review_retests(self):
        flow = after_repair()
        flow.request_failures.append(dict(reason="timeout"))
        self.assertTrue(flow.verify_after_failure(BUDGET))
        self.assertEqual(flow.before_step(5, BUDGET, 0).args, TEST.args)
