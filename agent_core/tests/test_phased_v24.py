"""Use synthetic public edits and compile diagnostics only."""
from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.tests.test_phased_v7 import BUDGET, TEST, changed, failure, workflow
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v15 import ready, SITE, PAIR
from agent_core.tests.test_phased_v21 import EXTRA, challenge
from agent_core.tests.test_phased_v23 import REVIEW, SRC, PATCH, proposal


def repair(kind="syntax", prior=False, **features):
    flow = workflow(features=features)
    run_test(flow, 1, failure("AssertionError: baseline"))
    flow.phase = "edit"
    changed(flow, 2)
    flow.phase = "verify"
    run_test(flow, 3, failure("AssertionError: residual"))
    if prior:
        flow.review_attempt = {"step": 2}
    action = Action("replace_text", dict(path="lib/task.py", old="def f(x, y):", new="def f(x, x):"))
    issue = dict(kind=kind, line=7, detail="duplicate argument 'x' in function definition")
    bounds = dict(start=7, end=7, delta=0, findings=[issue], truncated=False)
    flow.observe(action, dict(ok=True, source_changes=["lib/task.py"], python_review={"lib/task.py": bounds}),
                 4, BUDGET)
    return flow


class SyntaxRepairTests(unittest.TestCase):
    def test_signature_one_correction_and_original_retest(self):
        flow = repair()
        self.assertEqual(flow.review_kind, "repair_syntax")
        self.assertIsNone(flow.before_step(5, BUDGET, 0))
        hint = flow.guidance(BUDGET, 0)
        self.assertIn("def f(x, x)", hint)
        self.assertIn("def f(x, y)", hint)
        fix = Action("replace_text", dict(path="lib/task.py", old="f(x, x)", new="f(x, y)"))
        self.assertIsNone(flow.reject(fix, [], 6, BUDGET, 0))
        flow.observe(fix, dict(ok=True, source_changes=["lib/task.py"]), 5, BUDGET)
        self.assertFalse(flow.review_issues)
        self.assertEqual(flow.rounds[-1]["revision"], 3)
        self.assertEqual(flow.phase, "retest")
        self.assertEqual(flow.before_step(6, BUDGET, 0).args, TEST.args)

    def test_wrong_path_decline_and_failed_write_retest(self):
        for path in ("other.py", "lib/task.py", None):
            flow = repair()
            fix = Action("replace_text", dict(path=path, old="x", new="y")) if path else TEST
            denied = flow.reject(fix, [], 6, BUDGET, 0)
            if path == "lib/task.py":
                self.assertIsNone(denied)
                flow.observe(fix, dict(ok=False), 5, BUDGET)
            else:
                self.assertTrue(denied)
            self.assertEqual(flow.phase, "retest")
            self.assertEqual(flow.before_step(6, BUDGET, 0).args, TEST.args)

    def test_disabled_or_exhausted(self):
        for kw in (dict(prior=True), dict(static_review=False), dict(repair_syntax=False), dict(kind="other")):
            self.assertEqual(repair(**kw).phase, "retest")

    def test_denial_timeout_and_permission(self):
        def deny(_):
            raise PolicyBudgetExceeded("limit")
        for mode in ("seconds", "steps", "actions", "cost", "permission", "timeout"):
            flow, budget = repair(), BUDGET
            if mode in {"seconds", "steps", "actions"}:
                budget = replace(budget, **{"remaining_"+mode: 70 if mode == "seconds" else 2})
            elif mode == "cost":
                flow.check_reserve = deny
            elif mode == "permission":
                flow.is_readable_file = lambda p: p.startswith("tests/")
            else:
                flow.request_failures.append(dict(reason="timeout"))
                self.assertTrue(flow.verify_after_failure(budget))
            self.assertEqual(flow.before_step(5, budget, 0).args, TEST.args)
            self.assertEqual(flow.phase, "retest")


def split(patch=PATCH, **features):
    flow = challenge(features=features)
    flow.consumer = REVIEW.copy()
    flow.source_lines.update(SRC)
    flow.read_sources.update(SRC)
    flow.phase = "edit"
    changed(flow, 5)
    flow.observe(proposal(patch), dict(ok=False, kind="tool"), 6, BUDGET)
    return flow


class SplitTests(unittest.TestCase):
    def test_recover_two_slots_and_keep_verification(self):
        flow = split()
        for left in (13, 12):
            budget = replace(BUDGET, remaining_actions=left)
            self.assertIsNone(flow.before_step(20-left, budget, 0))
            self.assertNotIn("read_lines", flow.prompt_tools(budget, 0))
            self.assertIn("跨文件补丁未应用", flow._cross_file_advice())
        self.assertEqual(flow.before_step(9, replace(BUDGET, remaining_steps=11), 0).args, TEST.args)
        self.assertEqual(flow.revision, 1)

    def test_no_extension_for_unseen_invalid_single_disabled_or_revoked(self):
        denied = split()
        denied.is_readable_file = lambda p: p.startswith("tests/")
        for flow in (split("bad"), split(PATCH.replace("lib/core.py", "unseen.py")),
                     split(PATCH.split("--- a/lib/compare.py")[0]), split(split_edits=False), denied):
            self.assertFalse(flow._pending_edits())
            self.assertEqual(flow.before_step(7, replace(BUDGET, remaining_actions=10), 0).args, TEST.args)

    def test_only_confirmed_changes_remove_pending_paths(self):
        flow = split()
        path = REVIEW["pair"]["path"]
        fix = Action("replace_text", dict(path=path, old="a", new="b"))
        flow.observe(fix, dict(ok=False), 7, BUDGET)
        self.assertEqual(flow._pending_edits(), sorted(SRC))
        flow.observe(fix, dict(ok=True, source_changes=[path]), 8, BUDGET)
        self.assertEqual(flow._pending_edits(), [REVIEW["caller"]["path"]])
        self.assertEqual(flow.split_history[-1]["written"], [path])


def linked(**features):
    flow = ready(**features)
    flow.variant_target = EXTRA
    flow.phase = "repair"
    flow.rounds = [dict(execution_confirmed=True, partial=dict(remaining=["case"]))]
    flow.test_args = TEST.args
    flow.dispatch_checks = [dict(revision=flow.revision, observed_returns=["None", "True"])]
    return flow


class LinkedRepairTests(unittest.TestCase):
    def test_requires_fresh_chain_partial_and_unknown_result(self):
        for mode in ("normal", "old", "resolved", "no_partial", "caller_written", "disabled"):
            flow = linked(linked_repair=mode != "disabled")
            if mode == "old":
                flow.revision += 1
            elif mode == "resolved":
                flow.dispatch_checks[-1]["observed_returns"] = ["False"]
            elif mode == "no_partial":
                flow.rounds[-1].pop("partial")
            elif mode == "caller_written":
                flow.edited_sources.add(SITE)
            ok = flow._repair_review([PAIR], Action("replace_text"), {})
            self.assertEqual(ok, mode == "normal")
            if ok:
                self.assertIn("super().f(data)", flow.guidance(BUDGET, 0))
                self.assertEqual(list(flow.review_issues), [SITE])
                flow.is_readable_file = lambda p: False
                self.assertEqual(flow.before_step(10, BUDGET, 0).args, TEST.args)
                self.assertEqual(flow.phase, "retest")

    def test_inspection_reserve(self):
        flow = linked()
        self.assertTrue(flow._inspection_options(replace(BUDGET, remaining_steps=7), 0))
        self.assertFalse(flow._inspection_options(replace(BUDGET, remaining_steps=6), 0))
        self.assertTrue(linked(linked_repair=False)._inspection_options(replace(BUDGET, remaining_steps=6), 0))
