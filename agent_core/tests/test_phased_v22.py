"""Challenge scheduling and public red/green loops without any model or repository."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.context import ReadWindow
from agent_core.tests.test_phased_v7 import BUDGET, NODE, changed, failure, workflow
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE, observe
from agent_core.tests.test_phased_v15 import lines
from agent_core.tests.test_phased_v21 import REG, challenge, passing, variant

GREEN = dict(status="passed", passed=1, failed=0, returncode=0, failure_cases=[])
READ = Action("read_lines", dict(path=SITE, start=1, end=2))


def source(flow):
    flow.window = ReadWindow()
    observe(flow, 2, SITE, lines(1, "def foo():\n    return 17"))
    return flow


def regression(flow, step):
    action = flow.before_step(step, BUDGET, 0)
    assert action.args["paths"] == [REG]
    result = failure("", command=["pytest", "--junitxml=x", REG], **GREEN)
    flow.observe(action, dict(ok=True, result=result), step, BUDGET)


class ChallengeReserveTests(unittest.TestCase):
    def test_deadline_is_enforced_by_both_interfaces(self):
        for limit in ("remaining_steps", "remaining_actions"):
            flow = source(challenge())
            budget = replace(BUDGET, **{limit: 16})
            self.assertIsNone(flow.before_step(15, budget, 0))
            self.assertTrue(flow.reject(READ, [], 6, budget, 0))
            self.assertNotIn("read_lines", flow.prompt_tools(budget, 0))
            self.assertIn("replace_text", flow.prompt_tools(budget, 0))
            self.assertIn("写入窗口", flow.guidance(budget, 0))
            self.assertEqual(flow.summary()["reserve_step"], 15)

    def test_not_armed_for_unrelated_tasks_or_without_evidence(self):
        for flow in (challenge(), source(workflow()), source(challenge(features={"reserve_variants": False}))):
            budget = replace(BUDGET, remaining_actions=14)
            flow.before_step(17, budget, 0)
            self.assertFalse(flow.write_due)
            self.assertIn("read_lines", flow.prompt_tools(budget, 0))

    def test_edited_target_is_verified_with_ten_left(self):
        flow = source(challenge())
        flow.phase = "edit"
        changed(flow, 16)
        action = flow.before_step(21, replace(BUDGET, remaining_actions=10), 0)
        self.assertEqual(action.args["paths"], [NODE])
        self.assertEqual(flow.phase, "verify")

    def test_current_version_recall_and_permission_recheck(self):
        for revoke in ("none", "permission", "change"):
            flow = source(challenge())
            flow.steps_used = 8
            decision = {}
            self.assertTrue(flow.refine_read(READ, decision))
            self.assertEqual(decision["read_resolution"], "recalled")
            if revoke == "permission":
                flow.is_readable_file = lambda p: False
            if revoke == "change":
                flow.memory.invalidate(SITE, 1, {})
            flow.steps_used += 1
            text = flow.guidance(BUDGET, 0)
            self.assertEqual("按请求重显" in text, revoke == "none")
            self.assertIsNone(flow.refine_read(READ, {}))

    def test_no_recall_of_incomplete_ranges_or_clipped_rows(self):
        for content in ({1: "abc"}, {1: "abc", 2: "x"*500}, {1: "abc", 2: "a\nb"}):
            flow = source(challenge())
            flow.memory.current[SITE] = content
            self.assertIsNone(flow.refine_read(READ, {}))
        self.assertIsNone(source(challenge(features={"evidence_handoff": False})).refine_read(READ, {}))


class PeerAdviceTests(unittest.TestCase):
    def peer(self, **features):
        flow = source(challenge(features=features))
        flow.consumer = dict(pair=dict(path=SITE), types=["Bag", "List"], handlers=["compare"])
        flow.memory.remember(SITE, lines(3, "@dispatch(Bag, Tree) # rule\ndef compare(x, y):\n    pass"))
        return flow

    def test_only_confirmed_neighboring_overload(self):
        flow = self.peer()
        self.assertIn("Tree", flow._peer_advice())
        flow.source_lines[SITE][4] = "def other(x, y):"
        self.assertFalse(flow._peer_advice())
        flow.source_lines[SITE][4] = "def compare(x, y):"
        flow.source_lines[SITE][3] = "@dispatch(Bag, List)"
        self.assertFalse(flow._peer_advice())

    def test_stale_disabled_or_revoked(self):
        self.assertFalse(self.peer(peer_comparison=False)._peer_advice())
        flow = self.peer()
        flow.is_readable_file = lambda p: False
        self.assertFalse(flow._peer_advice())
        flow = self.peer()
        flow.memory.invalidate(SITE, 1, {})
        self.assertFalse(flow._peer_advice())


class VariantFeedbackTests(unittest.TestCase):
    def test_two_repairs_recheck_both_targets(self):
        flow = passing()
        for step in (5, 8):
            variant(flow, step)
            self.assertTrue(flow.correcting)
            self.assertIn("test_module.test_render", flow.guidance(BUDGET, 0))
            changed(flow, step+1)
            self.assertEqual(flow.before_step(step+2, BUDGET, 0).args["paths"], [NODE])
            run_test(flow, step+2, failure("", **GREEN))
        variant(flow, 11, **GREEN)
        regression(flow, 12)
        self.assertEqual(flow.verification_status, "passed")
        self.assertEqual(flow.first_test_step, 4)
        self.assertEqual([x["revision"] for x in flow.variants], [1, 2, 3])

    def test_no_third_correction_or_false_green(self):
        flow = passing()
        for step in (5, 8):
            variant(flow, step)
            changed(flow, step+1)
            run_test(flow, step+2, failure("", **GREEN))
        variant(flow, 11)
        self.assertFalse(flow.correcting)
        regression(flow, 12)
        self.assertEqual(flow.probe["regression"], "passed")
        self.assertEqual(flow.verification_status, "failed")

    def test_final_two_slots_for_challenge_and_regression(self):
        flow = passing()
        self.assertEqual(flow.before_step(5, replace(BUDGET, remaining_actions=2), 0).args["paths"], [flow.variant_target])
        variant(flow, skipped=1)
        regression(flow, 6)
        self.assertEqual(flow.verification_status, "incomplete")

    def test_final_slot_always_for_regression(self):
        flow = passing()
        self.assertEqual(flow.before_step(5, replace(BUDGET, remaining_steps=1), 0).args["paths"], [REG])
        regression(flow, 5)
        self.assertEqual(flow.variants[-1]["outcome"], "withheld")
        self.assertEqual(flow.verification_status, "incomplete")

    def test_four_left_allows_edit_without_another_read(self):
        flow = passing()
        variant(flow)
        budget = replace(BUDGET, remaining_actions=4)
        self.assertIsNone(flow.before_step(6, budget, 0))
        self.assertNotIn("read_lines", flow.prompt_tools(budget, 0))
        self.assertTrue(flow.correcting)
        changed(flow, 6)
        run_test(flow, 7, failure("AssertionError: regressed"))
        self.assertEqual(flow.phase, "done")
        self.assertEqual(flow.verification_status, "failed")
