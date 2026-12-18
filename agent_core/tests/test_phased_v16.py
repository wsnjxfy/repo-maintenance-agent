"""Synthetic visible failures, interrupted decisions and one-hop dispatch repairs."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.tests.test_phased_v7 import BUDGET, TEST
from agent_core.tests.test_phased_v12 import SITE, PAIR, observe
from agent_core.tests.test_phased_v13 import replace_rule, write
from agent_core.tests.test_phased_v15 import CALLER, PROBE, TASK, ask, example, lines, ready


HELPER = """def decide(a, b):
    if not all(isinstance(x, Atom) for x in a.parts):
        return None
    if b.empty:
        return False
    return matches(a, b)

"""
RULES = """@dispatch(Node, Box)
def compare(left, right):
    return results[decide(left, right)]

@dispatch(Box, Node)
def compare(left, right):
    return results[decide(right, left)]
"""


def missing(**features):
    flow = ready(caller="", **features)
    assert "caller_read_step" not in flow.consumer
    return flow


def interrupted(flow, reason="timeout"):
    flow.observe(Action("read_lines", dict(path=PROBE)), dict(ok=True, result=example()), 8, BUDGET)
    flow.guidance(BUDGET, 0, task=TASK)
    attempt = dict(step=8, attempt=1, kind="initial", failure_kind=reason,
                   timed_out=reason=="timeout", consecutive_blanks=2)
    assert flow.request_failed(dict(step=8), attempt, TimeoutError(), BUDGET)
    assert flow.before_step(9, BUDGET, 0) is None
    return flow


def authored(code=HELPER+RULES, action=None, **features):
    flow = ready(**features)
    flow.phase = "edit"
    write(flow, action or replace_rule(code), 8, PAIR)
    flow.steps_used = 9
    return flow


class CallerCaptureTests(unittest.TestCase):
    def test_one_bounded_read_charged_to_focus(self):
        flow = missing()
        action = flow.before_step(8, BUDGET, 0)
        self.assertEqual(action.tool, "read_lines")
        self.assertEqual(action.args, dict(path=SITE, start=160, end=182))
        observe(flow, 8, SITE, lines(169, CALLER))
        self.assertEqual(flow.focused_reads, 1)
        self.assertIsNone(flow.before_step(9, BUDGET, 0))
        self.assertIn("追踪后续用途", flow.guidance(BUDGET, 0))

    def test_read_failure_or_new_gap_does_not_loop(self):
        for obs in (dict(ok=False), dict(ok=True, result=dict(path=SITE, lines=lines(161,"pass")))):
            flow = missing()
            flow.observe(flow.before_step(8, BUDGET, 0), obs, 8, BUDGET)
            self.assertIsNone(flow.before_step(9, BUDGET, 0))
            self.assertNotIn("追踪后续用途", flow.guidance(BUDGET, 0))

    def test_disabled_missing_context_or_duplicate(self):
        for flow in (ready(), missing(caller_capture=False), missing(consumer_chain=False),
                     missing(caller_hint=False)):
            self.assertIsNone(flow.before_step(8, BUDGET, 0))
        for path, number in ((SITE, 53), (PAIR, 30)):
            flow = missing()
            del flow.source_lines[path][number]
            self.assertIsNone(flow.before_step(8, BUDGET, 0))

    def test_permission_and_scope(self):
        for mode in ("read", "edit", "candidate", "tool", "quota", "revision", "recovery"):
            flow = missing()
            if mode == "read":
                flow.is_readable_file = lambda p: p != SITE
            elif mode == "edit":
                flow.is_editable_path = lambda p: p != PAIR
            elif mode == "candidate":
                flow.candidates.remove(SITE)
            elif mode == "tool":
                flow.enabled_specs.pop("read_lines")
            elif mode == "quota":
                flow.focused_reads = flow.read_limit
            elif mode == "revision":
                flow.revision = 1
            else:
                flow.recovery_step = 8
            self.assertIsNone(flow.before_step(8, BUDGET, 0), mode)

    def test_reserves_result_in_no_read(self):
        for opts in (dict(remaining_steps=8), dict(remaining_actions=7), dict(remaining_seconds=450)):
            self.assertIsNone(missing().before_step(8, replace(BUDGET, **opts), 0))
        self.assertIsNone(missing().before_step(8, BUDGET, 450000))


class RecoveryEvidenceTests(unittest.TestCase):
    def test_attempt_does_not_equal_delivery(self):
        for reason in ("timeout", "connection", "blank"):
            flow = interrupted(ready(), reason)
            self.assertFalse(flow.consumer_checks)
            self.assertEqual(flow.request_failures[0]["interrupted_checks"], ["chain", "example"])
            hint = flow.guidance(BUDGET, 0, task=TASK)
            for term in ("恢复已核实线索", "solve", "convert(Box)", "170"):
                self.assertIn(term, hint)
            flow.guidance_used()
            self.assertEqual(flow.consumer_checks["recovery"]["restored"], ["chain", "example"])
            self.assertEqual(flow.consumer_checks["example"]["guidance_step"], 9)
            flow.steps_used = 10
            self.assertNotIn("恢复已核实线索", flow.guidance(BUDGET, 0, task=TASK))
            self.assertFalse(flow._offered_checks)

    def test_no_interrupted_proof_no_recovery_hint(self):
        for flow in (ready(recovery_evidence=False), ready(consumer_chain=False, example_coverage=False)):
            interrupted(flow)
            self.assertNotIn("恢复已核实线索", flow.guidance(BUDGET, 0, task=TASK))

    def test_current_task_source_or_permissions_changed(self):
        for mode in ("task", "site", "target", "revision", "caller"):
            flow = interrupted(ready())
            if mode == "site":
                flow.is_readable_file = lambda p: p != SITE
            elif mode == "target":
                flow.is_readable_file = lambda p: p != PROBE
            elif mode == "caller":
                flow.source_lines[SITE].pop(171)
            elif mode == "revision":
                flow.revision += 1
            hint = flow.guidance(BUDGET, 0, task="" if mode == "task" else TASK)
            self.assertEqual(".convert(Box)" in hint, mode == "caller")
            self.assertEqual("solve" in hint, mode in {"target", "task"})

    def test_failed_recovery_is_not_an_action(self):
        flow = interrupted(ready())
        flow.guidance(BUDGET, 0, task=TASK)
        attempt = dict(step=9, attempt=1, kind="timeout_recovery", failure_kind="timeout", timed_out=True)
        self.assertFalse(flow.request_failed(dict(step=9), attempt, TimeoutError(), BUDGET))
        self.assertFalse(flow.consumer_checks)
        self.assertEqual(flow.recovery_step, 9)


class ForwardingTests(unittest.TestCase):
    def test_tracks_direct_and_wrapped_delegation_separately(self):
        for rules in (RULES, RULES.replace("results[", "").replace("]", "")):
            flow = authored(HELPER+rules)
            check, = flow.dispatch_checks
            self.assertEqual(check["observed_returns"], ["expression"])
            self.assertEqual(check["helper"], dict(name="decide", observed_returns=["False","None","expression"]))
            self.assertIn("复核辅助函数", flow.guidance(BUDGET, 0))
            flow.guidance_used()
            self.assertEqual(check["guidance_step"], 9)
            self.assertNotIn("复核辅助函数", flow.guidance(BUDGET, 0))

    def test_three_successful_edit_forms(self):
        code = HELPER+RULES
        patch = (f"--- a/{PAIR}\n+++ b/{PAIR}\n@@ -20,0 +21,{len(code.splitlines())} @@\n"
                 + "".join("+"+s+"\n" for s in code.splitlines()))
        for action in (Action("apply_patch",dict(patch=patch)), replace_rule(code),
                       Action("edit_lines",dict(path=PAIR, start=20, end=22, new=code))):
            self.assertIn("helper", authored(action=action).dispatch_checks[0])

    def test_missing_ambiguous_or_unrelated_helpers(self):
        for code in (RULES, HELPER+HELPER+RULES, HELPER+RULES.replace("decide(right", "other(right"),
                     HELPER+RULES.replace("decide(left, right)", "decide(left, left)"),
                     HELPER+RULES.replace("decide(", "obj.decide("),
                     HELPER.replace("a.parts", "config.parts")+RULES,
                     HELPER.replace("return None", "return True")+RULES,
                     HELPER+"decide = other\n"+RULES, "@cache\n"+HELPER+RULES,
                     HELPER+RULES+"def broken(", HELPER+RULES.replace("decide(", "wrapper(decide(").replace(")]", "))]")):
            with self.subTest(code=code):
                flow = authored(code)
                self.assertFalse(any("helper" in c for c in flow.dispatch_checks))
                ask(flow, TEST)
                self.assertEqual(flow.phase, "verify")

    def test_no_false_signal_from_nested_function(self):
        code = ("def decide(a,b):\n    def inner(x):\n        if isinstance(x, Atom): return None\n"
                "    return matches(a,b)\n\n"+RULES)
        self.assertNotIn("helper", authored(code).dispatch_checks[0])

    def test_only_one_hold_and_direct_reproposal(self):
        flow = authored()
        self.assertIn("验证前复核一次", ask(flow, TEST))
        self.assertEqual(flow.phase, "edit")
        self.assertIsNone(flow.before_step(10, BUDGET, 0))
        ask(flow, TEST)
        self.assertEqual(flow.phase, "verify")
        self.assertEqual(len(flow.blocked_edits), 1)
        self.assertEqual(flow.direct_test(TEST, BUDGET, {}).args, TEST.args)

    def test_disabled_or_no_chain_does_not_hold(self):
        for flow in (authored(helper_dispatch=False), authored(dispatch_guidance=False),
                     authored(consumer_chain=False)):
            ask(flow, TEST)
            self.assertEqual(flow.phase, "verify")
            self.assertFalse(flow.blocked_edits)

    def test_correcting_caller_in_last_edit_slot_keeps_verification(self):
        flow = authored(multi_file=False)
        write(flow, Action("edit_lines", dict(path="lib/other.py")), 9, "lib/other.py")
        self.assertIsNone(flow.before_step(10, BUDGET, 0))
        self.assertIn("验证前复核一次", ask(flow, TEST))
        self.assertIsNone(flow.before_step(11, BUDGET, 0))
        fix = Action("replace_text", dict(path=SITE, old="return solve(answer)",
                                          new="return solve(answer) if numeric(answer) else answer"))
        self.assertIsNone(ask(flow, fix))
        write(flow, fix, 11, SITE)
        self.assertEqual(flow.dispatch_checks[0]["invalidated_step"], 11)
        self.assertEqual(flow.phase, "verify")
        self.assertEqual(flow.before_step(12, BUDGET, 0).args, TEST.args)
        self.assertEqual(flow.revision, 3)

    def test_failed_or_unrelated_write_cannot_trigger_a_hold(self):
        for ok, paths in ((False, [PAIR]), (True, []), (True, [PAIR, SITE])):
            flow = ready()
            flow.phase = "edit"
            flow.observe(replace_rule(HELPER+RULES), dict(ok=ok, source_changes=paths), 8, BUDGET)
            self.assertFalse(flow.dispatch_checks)
            self.assertIsNone(flow._helper_review(BUDGET, 0))

    def test_review_invalidation_or_permission_loss(self):
        for path in (SITE, PAIR):
            for mode in ("reedit", "permission"):
                flow = authored()
                if mode == "reedit":
                    write(flow, replace_rule(), 9, path)
                else:
                    flow.is_readable_file = lambda p: p != path
                self.assertNotIn("复核辅助函数", flow.guidance(BUDGET, 0))
                ask(flow, TEST)
                self.assertEqual(flow.phase, "verify")
        flow = authored()
        flow.source_lines[SITE][171] = "        return result"
        ask(flow, TEST)
        self.assertEqual(flow.phase, "verify")

    def test_defer_to_static_review_and_existing_holds(self):
        flow = authored()
        flow.review_issues[PAIR] = [dict(kind="syntax")]
        ask(flow, TEST)
        self.assertEqual(flow.phase, "review")
        flow = authored()
        flow.blocked_edits.append(dict(step=7))
        ask(flow, TEST)
        self.assertEqual(flow.phase, "verify")

    def test_reserve_does_not_prevent_public_verification(self):
        def depleted(_):
            raise PolicyBudgetExceeded
        for budget, used, check in ((BUDGET, 450000, None), (BUDGET, 0, depleted),
                                    (replace(BUDGET, remaining_seconds=400), 0, None),
                                    (replace(BUDGET, remaining_actions=7), 0, None)):
            flow = authored()
            flow.check_reserve = check
            ask(flow, TEST, budget, used)
            self.assertEqual(flow.phase, "verify")
            self.assertFalse(flow.dispatch_checks[0]["held"])
