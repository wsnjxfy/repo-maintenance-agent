"""Clock and transition tests using synthetic sources, public results and fake time."""
from dataclasses import replace
import unittest

from agent_core.agent import WorkflowBudget, WorkflowBudgetReserved
from agent_core.tests.test_phased_v7 import NODE, changed, failure
from agent_core.tests.test_phased_v12 import PAIR, SITE
from agent_core.tests.test_phased_v15 import ready
from agent_core.tests.test_phased_v21 import EXTRA, REG, passing
from scripts.run_task import phased_budget

WIDE = WorkflowBudget(70, 52, 1100, 60)
LONG = WorkflowBudget(70, 52, 7000, 180)


def active(**features):
    f = ready(**features)
    f.extended = f.reserve_variants = True
    f.variant_target = EXTRA
    f.is_editable_path = lambda path: not path.startswith("tests/")
    f.max_total_tokens = 960000
    f.regression_targets = [REG]
    f.focused = False
    return f


def after_variant(seconds, *, timed=True, actions=15, valid=True):
    f = passing(features=dict(challenge_timing=timed))
    f.extended = True
    f.consumer = ready().consumer
    budget = WorkflowBudget(28, actions, seconds, 60)
    test = f.before_step(5, WIDE, 0)
    result = failure("AssertionError: differs", command=["pytest", "--junitxml=x", EXTRA],
                     first_exception=dict(name="test_late", exception="AttributeError: missing method"),
                     case_set_sha256="variants" if valid else None)
    f.observe(test, dict(ok=True, result=result), 5, budget)
    return f, budget


class TimingTests(unittest.TestCase):
    def test_extended_profiles_have_identical_non_time_limits(self):
        base, relaxed = map(phased_budget, ["extended", "extended-long"])
        for key in ("max_steps", "max_actions", "max_tokens", "max_total_tokens", "budget_usd"):
            self.assertEqual(base[key], relaxed[key])
        self.assertEqual(base["wall_time_seconds"], 1200)
        self.assertEqual([relaxed[k] for k in ("wall_time_seconds", "request_timeout_seconds",
                         "visible_test_timeout_seconds")], [7200, 600, 180])

    def test_reads_end_after_confirmed_pair_and_caller(self):
        f = active()
        f.before_step(8, WIDE, 0)
        self.assertEqual(f.timing["write_at"], 19)
        self.assertIn("12 个动作", f.guidance(WIDE, 0))
        f.location_actions = 18
        f.before_step(19, WIDE, 0)
        self.assertFalse(f.write_due)
        f.location_actions += 1
        f.before_step(20, WIDE, 0)
        self.assertTrue(f.write_due)
        self.assertNotIn("read_lines", f.prompt_tools(WIDE, 0))
        self.assertNotIn("search_regex", f.prompt_tools(WIDE, 0))
        self.assertIn("replace_text", f.prompt_tools(WIDE, 0))
        self.assertEqual(f.timing["evidence_write"]["step"], 20)

    def test_stale_revoked_and_disabled_do_not_force_a_write(self):
        for mode in ("revoked", "unread", "stale", "off", "standard"):
            f = active(challenge_timing=mode != "off")
            if mode == "revoked":
                f.is_readable_file = lambda path: path != PAIR
            if mode == "unread":
                f.source_lines[SITE].pop(f.consumer["caller"]["line"])
            if mode == "stale":
                f.source_lines.pop(PAIR)
            if mode == "standard":
                f.extended = False
            f.location_actions = 25
            f.before_step(28, WIDE, 0)
            self.assertNotIn("ready_step", f.timing)
            self.assertFalse(f.write_due)

    def test_clock_triggers_write_then_verification_without_spending_repair_time(self):
        f = active()
        f.before_step(8, replace(WIDE, remaining_seconds=960), 0)
        self.assertTrue(f.write_due)
        self.assertIn("time_write", f.timing)
        f.phase = "edit"
        changed(f, 8)
        self.assertEqual(f.guard_request(replace(WIDE, remaining_seconds=790), 0, 10000), 70)
        with self.assertRaises(WorkflowBudgetReserved):
            f.guard_request(replace(WIDE, remaining_seconds=740), 0, 10000)
        check = f.before_step(9, replace(WIDE, remaining_seconds=720), 0)
        self.assertEqual(check.args["paths"], [NODE])
        self.assertIn("time_verify", f.timing)

    def test_early_batch_preserves_verification(self):
        f = active()
        f.before_step(8, WIDE, 0)
        f.phase = "edit"
        changed(f, 10)
        self.assertIsNone(f.before_step(15, WIDE, 0))
        self.assertEqual(f.before_step(16, WIDE, 0).args["paths"], [NODE])
        self.assertEqual(f.timing["batch_verify"]["step"], 16)

    def test_long_profile_two_timeouts_fall_back_to_primary(self):
        f = active()
        f.model_timeout = 600
        f.before_step(8, LONG, 0)
        self.assertEqual(f.timing["verify_reserve_seconds"], 2880)
        f.phase = "edit"
        changed(f, 9)
        self.assertEqual(f.guard_request(LONG, 0, 10000), 600)
        for step in (10, 11):
            b = replace(LONG, remaining_seconds=7000-(step-9)*600)
            f.steps_used = step
            self.assertTrue(f.request_failed(dict(step=step),dict(attempt=1, kind="initial",
                              timed_out=True, step=step),TimeoutError(), b))
        self.assertEqual(f.request_failures[-1]["fallback"], "verify")
        self.assertEqual(f.before_step(12, b, 0).args["paths"], [NODE])
        self.assertEqual(f.recovery_step, 11)

    def test_tight_correction_leaves_three_tests_and_shortens_request(self):
        f, b = after_variant(213)
        self.assertTrue(f.correcting)
        self.assertIsNone(f.before_step(6, b, 0))
        self.assertTrue(f.write_due)
        self.assertNotIn("read_lines", f.prompt_tools(b, 0))
        self.assertIn("AttributeError: missing method", f.guidance(b, 0))
        self.assertEqual(f.guard_request(b, 0, 10000), 33)
        with self.assertRaises(WorkflowBudgetReserved):
            f.guard_request(replace(b, remaining_seconds=209), 0, 10000)
        f.guidance_used()
        self.assertEqual(f.variants[-1]["feedback_action_step"], 6)
        changed(f, 6)
        good = failure("", status="passed", passed=1, failed=0, returncode=0, failure_cases=[])
        for step, target in ((7, NODE), (8, EXTRA), (9, REG)):
            budget = replace(b, remaining_seconds=(10-step)*60)
            req = f.before_step(step, budget, 0)
            self.assertEqual(req.args["paths"], [target])
            result = dict(good, command=["pytest", "--junitxml=x", target],
                          case_set_sha256="variants" if target == EXTRA else "set")
            f.observe(req, dict(ok=True, result=result), step, budget)
        self.assertEqual(f.verification_status, "passed")

    def test_regression_preserved_if_clock_too_short_or_evidence_invalid(self):
        for remaining, opts in [(209, {}), (213, dict(actions=4)), (213, dict(timed=False)),
                                (600, dict(valid=False))]:
            flow, b = after_variant(remaining, **opts)
            self.assertFalse(flow.correcting)
            self.assertEqual(flow.before_step(6, b, 0).args["paths"], [REG])

    def test_optional_repair_inspections_yield_to_correction(self):
        f = active()
        f.phase = "repair"
        f.rounds = [{}]
        f.test_args = dict(paths=[NODE], timeout_seconds=60)
        self.assertTrue(f._inspection_options(WIDE, 0))
        self.assertFalse(f._inspection_options(replace(WIDE, remaining_seconds=480), 0))
        self.assertEqual(f.guard_request(replace(WIDE, remaining_seconds=270), 0, 10000), 90)
