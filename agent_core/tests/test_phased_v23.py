"""Public multi-file handoff and counterexample scheduling, without model traffic."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.challenge import EditContext, failure_brief
from agent_core.tests.test_phased_v7 import BUDGET, failure
from agent_core.tests.test_phased_v21 import EXTRA, REG, passing, variant

PAIR = "lib/compare.py"
SITE = "lib/core.py"
REVIEW = dict(read_ok=True, attribute="equals", caller=dict(path=SITE, line=4), frame=dict(path=SITE, line=2),
              pair=dict(path=PAIR, start=1, end=3))
SRC = {SITE: {1: "first()", 2: "old()", 3: "step()", 4: "super().check()"},
       PAIR: {1: "a = 1", 2: "b = 2"}}
PATCH = """--- a/lib/core.py
+++ b/lib/core.py
@@ -1,3 +1,3 @@
 first()
-old()
+if hasattr(x, 'op'): old()
 step()
--- a/lib/compare.py
+++ b/lib/compare.py
@@ -1,2 +1,5 @@
 a = 1
+@dispatch(A, B)
+def cmp(a, b):
+    return a == b
 b = 2
"""
BOUNDS = {SITE: dict(start=2, end=2, delta=0, truncated=False),
          PAIR: dict(start=2, end=1, delta=3, truncated=False)}
DUP = """--- a/lib/compare.py
+++ b/lib/compare.py
@@ -5,0 +6,4 @@
+from mod import A as AA, B as BB
+@dispatch(AA, BB)
+def cmp(a, b):
+    return None
"""


def proposal(patch):
    return Action("apply_patch", {"patch": patch})


def edited(allowed=bool, bounds=BOUNDS):
    edits = EditContext()
    edits.update(proposal(PATCH), [SITE, PAIR], bounds, REVIEW, SRC, allowed)
    return edits


def failed(**features):
    flow = passing(features=features)
    flow.consumer = REVIEW.copy()
    flow.edit_context = edited()
    variant(flow)
    return flow


class ChangedEvidenceTests(unittest.TestCase):
    def test_exact_multifile_hunks_and_rechecked_access(self):
        edits = edited()
        msg = edits.guidance(REVIEW, bool, 1)
        self.assertIn("super().check()", msg)
        self.assertIn("hasattr", msg)
        self.assertIn("return a == b", msg)
        self.assertIn("结构比较", msg)
        self.assertNotIn("2|old()", msg)
        self.assertFalse(edits.guidance(REVIEW, lambda p: False, 2))
        self.assertFalse(edited(lambda p: False).rows)

    def test_weak_review_moved_anchor_and_unseen_lines(self):
        edits = edited(bounds={SITE: dict(BOUNDS[SITE], delta=1)})
        self.assertNotIn("hasattr", edits.guidance(REVIEW, bool, 1))
        self.assertIn("5|super()", edits.guidance(REVIEW, bool, 1))
        self.assertFalse(edited(bounds={}).rows)
        e = EditContext()
        e.update(proposal(PATCH), [PAIR], BOUNDS, REVIEW, {PAIR: {1: "missing"}}, bool)
        self.assertFalse(e.inserted)

    def test_second_edit_invalidates_the_first(self):
        e = edited()
        self.assertEqual(e.other_risk(REVIEW, [PAIR]), SITE)
        self.assertEqual(e.other_risk(REVIEW, [SITE]), PAIR)
        self.assertIsNone(e.other_risk(REVIEW, [SITE, PAIR]))
        e.update(Action("revert_file"), [SITE], {}, REVIEW, {}, bool)
        self.assertNotIn("super()", e.guidance(REVIEW, bool, 2))
        self.assertIsNone(e.other_risk(REVIEW, [PAIR]))

    def test_alias_append_only(self):
        e = edited()
        self.assertTrue(e.repeated_dispatch(proposal(DUP), PAIR))
        self.assertFalse(e.repeated_dispatch(proposal(DUP.replace("AA, BB", "BB, AA")), PAIR))
        self.assertFalse(e.repeated_dispatch(proposal(PATCH), PAIR))
        self.assertFalse(e.repeated_dispatch(proposal(DUP.replace("6,4", "6,9")), PAIR))

    def test_counterexample_frames_are_bounded(self):
        data = failure("AssertionError: the value differs")
        data["stdout"] = "lib\\core.py:17: in caller\n../other.py:19: in unknown\ntest_a.py:21: in test_x"
        msg = failure_brief(data, lambda p: not p.startswith("test"))
        self.assertIn("lib/core.py:17", msg)
        self.assertNotIn("other", msg)
        self.assertNotIn("test_x", msg)
        self.assertIn("AssertionError", msg)


class CounterexampleTests(unittest.TestCase):
    def test_checked_regression_then_read_only_variant(self):
        flow = failed()
        request = flow.before_step(6, BUDGET, 0)
        self.assertEqual(request.args["paths"], [REG])
        result = failure("", status="passed", failed=0, passed=1, returncode=0, failure_cases=[],
                         command=["pytest", "--junitxml=x", REG])
        flow.observe(request, dict(ok=True, result=result), 6, BUDGET)
        self.assertEqual(flow.checkpoint_test["outcome"], "passed")
        self.assertEqual(flow.probe["regression"], "not_run")
        self.assertEqual(flow.verification_status, "pending_regression")
        read = flow.before_step(7, BUDGET, 0)
        self.assertEqual(read.args["path"], EXTRA.split("::")[0])
        self.assertIsNone(flow.reject(read, [], 6, BUDGET, 0))
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        self.assertTrue(flow.correcting)

    def test_no_checkpoint_when_short_and_no_read_on_revoked_permission(self):
        for flow in (failed(), failed(variant_checkpoint=False, counterexample_read=False)):
            self.assertIsNone(flow.before_step(6, replace(BUDGET, remaining_actions=5), 0))
            self.assertTrue(flow.write_due)
        flow = failed()
        flow.is_readable_file = lambda p: False
        self.assertIsNone(flow.before_step(6, BUDGET, 0))

    def test_block_duplicate_once_and_allow_direct_replacement(self):
        flow = failed()
        self.assertIn("别名", flow.reject(proposal(DUP), [], 6, BUDGET, 0))
        self.assertIsNone(flow.reject(proposal(DUP), [], 6, BUDGET, 0))
        self.assertIsNone(failed(edit_context=False).reject(proposal(DUP), [], 6, BUDGET, 0))

    def test_pair_review_has_one_extra_edit_only_if_funded(self):
        self.assertFalse(failed()._pair_correction([PAIR], replace(BUDGET, remaining_actions=3)))
        flow = failed()
        flow.correcting = False
        self.assertTrue(flow._pair_correction([PAIR], BUDGET))
        self.assertEqual(flow.review_kind, "paired")
        self.assertIn(SITE, flow.review_issues)
        self.assertIn("反例涉及", flow.guidance(BUDGET, 0))
        self.assertTrue(flow.reject(Action("run_visible_tests"), [], 6, BUDGET, 0))
        self.assertEqual(flow.phase, "verify")
