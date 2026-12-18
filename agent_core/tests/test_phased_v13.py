"""Synthetic public failures, per-file evidence and advisory dispatch checks."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.context import ReadWindow
from agent_core.tests.test_phased_v7 import BUDGET, TEST, failure
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import PAIR, SITE, observe, overload, pair, prepared


RULE = ("@dispatch(Box, Node)\ndef compare(left, right):\n"
        "    if left.ok:\n        return True\n    return None\n")


def remaining(receiver="Branch", attr="value", site="lib/core.py:50: in f", **updates):
    error = f"AttributeError: '{receiver}' object has no attribute '{attr}'"
    stdout = ("=== FAILURES ===\n___ test_render[compare] ___\n"
              "tests/test_output.py:8: in test_render\n    assert f(obj)\n"
              f"{site}\n    return obj.{attr}()\nE   {error}\n=== short test summary info ===\n")
    data = failure(error, collected=2, junit_case_records=2, passed=1, stdout=stdout)
    data["failure_cases"][0]["name"] = "test_module.test_render[compare]"
    return dict(data, **updates)


def replace_rule(new=RULE, old="# pending"):
    return Action("replace_text", dict(path=PAIR, old=old, new=new))


def write(flow, action, step, *paths):
    flow.observe(action, dict(ok=True, source_changes=list(paths)), step, BUDGET)


def repairing(path="lib/other.py", data=None, **features):
    flow = prepared(**features)
    flow.phase = "edit"
    write(flow, Action("replace_text", dict(path=path, old="x", new="y")), 6, path)
    flow.phase = "verify"
    run_test(flow, 7, data or remaining())
    return flow


class RepairEvidenceTests(unittest.TestCase):
    def test_retains_current_observations_after_window_eviction(self):
        flow = repairing()
        flow.window = ReadWindow()
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        hint = flow.guidance(BUDGET, 0)
        for text in ("复核剩余异常", "Tree 变成 Branch", "return obj.value()",
                     "compare", PAIR+":30", "真、假、未决"):
            self.assertIn(text, hint)
        self.assertFalse(any(flow.repair_inspections.values()))
        self.assertEqual(flow.rounds[0]["remaining_receiver"], "Branch")

    def test_requires_matching_frame_case_attribute_and_changed_receiver(self):
        for data in (remaining("Tree"), remaining(attr="name"), remaining(site="lib/core.py:51: in f"),
                     remaining(site="lib/core.py:50: in g"), remaining(truncated=True),
                     remaining(case_set_sha256="changed"), remaining(timeout_seconds=59),
                     remaining(command=["pytest", "--junitxml=x", "other.py"]), remaining(skipped=1)):
            flow = repairing(data=data)
            self.assertFalse(any("remaining_receiver" in r for r in flow.rounds))
        data = remaining()
        data["failure_cases"][0]["name"] = "other.test_render[compare]"
        self.assertNotIn("remaining_receiver", repairing(data=data).rounds[0])

    def test_consumer_edit_requires_new_call_site_observation(self):
        flow = repairing(SITE, multi_file=False)
        self.assertNotIn("return obj.value()", flow.guidance(BUDGET, 0))
        self.assertNotIn("复核剩余异常", flow.guidance(BUDGET, 0))
        observe(flow, 8, SITE, [dict(line=50, text="    return obj.value()")])
        self.assertIn("复核剩余异常", flow.guidance(BUDGET, 0))
        self.assertEqual(flow.repair_inspections["source"], 1)
        read = Action("read_lines", dict(path=PAIR, start=10, end=50))
        self.assertTrue(flow.reject(read, [], 6, BUDGET, 0))

    def test_dispatch_edit_requires_reconfirming_the_whole_pair(self):
        for rows, valid in ((pair(), False), (pair()+overload("Base", 38), True),
                            (pair()+overload("Other", 38), False),
                            (pair()+overload("Base", 38)+overload("Box", 42), False)):
            flow = repairing(PAIR)
            self.assertNotIn("复核剩余异常", flow.guidance(BUDGET, 0))
            observe(flow, 8, PAIR, rows)
            self.assertEqual(PAIR+":40" in flow.guidance(BUDGET, 0), valid)

    def test_visibility_and_recovery(self):
        for path in (SITE, PAIR):
            flow = repairing()
            flow.is_readable_file = lambda name: name != path
            self.assertNotIn("复核剩余异常", flow.guidance(BUDGET, 0))
            write(flow, replace_rule(), 8, PAIR)
            self.assertFalse(flow.dispatch_checks)
        flow = repairing()
        flow.recovery_step = flow.steps_used
        self.assertNotIn("复核剩余异常", flow._remaining_exception(flow.consumer))

    def test_no_additional_decision_when_reserve_is_tight(self):
        flow = repairing()
        self.assertIsNone(flow.before_step(8, replace(BUDGET, remaining_actions=1), 0))
        self.assertTrue(flow.stop_reason)
        self.assertEqual(flow.revision, 1)
        self.assertFalse(flow.dispatch_checks)

    def test_independent_switches_and_unchanged_retest(self):
        for a in (False, True):
            for b in (False, True):
                flow = repairing(repair_evidence=a, dispatch_review=b)
                self.assertEqual("复核剩余异常" in flow.guidance(BUDGET, 0), a)
                self.assertIsNone(flow.reject(replace_rule(), [], 6, BUDGET, 0))
                write(flow, replace_rule(), 8, PAIR)
                self.assertEqual(bool(flow.summary()["dispatch_checks"]), b)
                self.assertEqual(flow.before_step(9, BUDGET, 0).args, TEST.args)
                self.assertFalse(flow.blocked_edits)


class DispatchAuditTests(unittest.TestCase):
    def test_three_edit_forms_and_partial_replacement_module(self):
        patch = (f"diff --git a/{PAIR} b/{PAIR}\n--- a/{PAIR}\n+++ b/{PAIR}\n"
                 "@@ -20,0 +21,5 @@\n" + "".join("+"+s+"\n" for s in RULE.splitlines()))
        for action in (replace_rule(RULE+"@dispatch(Box, Box)\n"),
                       Action("edit_lines", dict(path=PAIR, start=20, end=22, new=RULE)),
                       Action("apply_patch", dict(patch=patch))):
            flow = repairing()
            write(flow, action, 8, PAIR)
            check, = flow.dispatch_checks
            self.assertEqual(check["observed_returns"], ["None", "True"])
            self.assertEqual(check["fallback_coverage"], "unverified")
            self.assertEqual(check["step"], 8)
            self.assertEqual(check["tool"], action.tool)

    def test_bidirectional_and_nested_scope(self):
        body = ("@dispatch(Node, Box)\ndef compare(a, b):\n"
                "    def helper():\n        return False\n    return other(a, b)\n")
        flow = repairing()
        write(flow, replace_rule(RULE+body), 8, PAIR)
        check, = flow.dispatch_checks
        self.assertEqual(check["overloads"], 2)
        self.assertEqual(check["observed_returns"], ["None", "True", "expression"])

    def test_no_signal_on_ambiguous_unrelated_or_incomplete_edits(self):
        for action in (replace_rule(RULE+RULE), replace_rule(old=RULE), replace_rule("return None"),
                       replace_rule(RULE.replace("Node", "Box")), replace_rule(RULE.replace("compare", "other")),
                       replace_rule(RULE.replace("return None", "return (")), Action("apply_patch", dict(patch="@@")),
                       Action("edit_lines", dict(path=PAIR, start=2, end=3, new=RULE))):
            flow = repairing()
            write(flow, action, 8, PAIR)
            self.assertFalse(flow.dispatch_checks)
            self.assertEqual(flow.phase, "retest")

    def test_consumer_changed_or_multiple_files(self):
        flow = repairing(SITE)
        write(flow, replace_rule(), 8, PAIR)
        self.assertFalse(flow.dispatch_checks)
        flow = repairing()
        write(flow, replace_rule(), 8, SITE, PAIR)
        self.assertFalse(flow.dispatch_checks)

    def test_failed_duplicate_and_noop_edits(self):
        flow = prepared()
        flow.phase = "edit"
        flow.observe(replace_rule(), dict(ok=False), 6, BUDGET)
        write(flow, replace_rule(), 7)
        self.assertFalse(flow.dispatch_checks)
        write(flow, replace_rule(), 8, PAIR)
        write(flow, replace_rule(), 9, PAIR)
        self.assertEqual([x["step"] for x in flow.dispatch_checks], [8])
