"""V9 contracts. Synthetic public evidence only, no dataset or real endpoint."""

import json
import unittest

from agent_core.agent import Action
from agent_core.context import compact_read
from agent_core.llm import LLMPolicy
from agent_core.repair import masking_edit, progress, residual
from agent_core.tests import test_phased_v7 as v7
from agent_core.tests import test_phased_workflow as f
from agent_core.tests.test_phased_v8c import disconnect, task
from contracts.public_cases import lost_warning, warning_assertion
from mvp.toy_task import ToyTask


def observe(flow, result, step):
    flow.observe(v7.TEST, dict(ok=True, result=result), step, v7.BUDGET)


def warning_repair(**flags):
    flow = v7.workflow(features=flags)
    flow.before_step(1, v7.BUDGET, 0)
    observe(flow, v7.failure(v7.WARNING), 1)
    flow.observe(Action("read_lines", dict(path="report.py")), dict(ok=True, result=dict(
        path="report.py", lines=[dict(line=35, text='logger.warning("unknown page %s", name)')])),
        2, v7.BUDGET)
    flow.phase = "edit"
    v7.changed(flow, 3)
    flow.phase = "verify"
    observe(flow, v7.failure(v7.WARNING), 4)
    return flow


def blank(_):
    return dict(choices=[dict(message=dict(content=" \t\n "), finish_reason="stop")],
                usage=dict(prompt_tokens=21, completion_tokens=7))


def failures(*names):
    result = v7.failure("AttributeError: missing member", failed=len(names), passed=2-len(names),
                        collected=2, junit_case_records=2)
    case, = result["failure_cases"]
    return dict(result, failure_cases=[dict(case, name=name) for name in names])


class RepairTests(unittest.TestCase):
    def test_prefers_fresh_unmodified_emitter_and_charges_inspection(self):
        flow = warning_repair()
        read = flow.before_step(5, v7.BUDGET, 0)
        self.assertEqual(read.args, dict(path="report.py", start=20, end=50))
        flow.observe(read, dict(ok=True, result=dict(path="report.py", lines=[
            dict(line=35, text='logger.warning("unknown page %s", name)')])), 5, v7.BUDGET)
        self.assertEqual(flow.repair_inspections["source"], 1)
        self.assertIn("report.py", flow.guidance(v7.BUDGET, 0))
        self.assertFalse(flow.before_step(6, v7.BUDGET, 0))
        for tool, args in (
            ("create_file", dict(path="sitecustomize.py", content="pass")),
            ("edit_lines", dict(path="core.py", start=1, end=2, new="logging.disable(100)")),
            ("apply_patch", dict(patch="--- /dev/null\n+++ b/UserCustomize.py\n@@ -0,0 +1 @@\n+x=1")),
            ("apply_patch", dict(patch="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+StreamHandler.emit = quiet")),
        ):
            self.assertIn("过滤", flow.reject(Action(tool, args), [], 6, v7.BUDGET, 0))
        self.assertEqual(len(flow.blocked_edits), 4)
        self.assertIsNone(flow.reject(Action("replace_text", dict(
            path="report.py", old="if invalid:", new="if invalid and not generated:")), [], 6, v7.BUDGET, 0))
        self.assertIsNone(masking_edit(Action("apply_patch", dict(
            patch="--- a/log.py\n+++ b/log.py\n@@ -1 +1 @@\n-logging.disable(100)\n+pass"))))
        self.assertIsNone(warning_repair(warning_guard=False).before_step(5, v7.BUDGET, 0))

    def test_warning_loss_keeps_original_signature_only_for_same_exit_assertion(self):
        old = warning_assertion(v7.failure(v7.WARNING))
        bare = v7.failure("AssertionError: assert 1 == 0")
        self.assertTrue(lost_warning(old, warning_assertion(bare)))
        for change in (dict(skipped=1), dict(errors=1), dict(collected=2), dict(case_set_sha256="b"),
                       dict(failure_cases=[]), dict(timed_out=True)):
            self.assertFalse(lost_warning(old, warning_assertion({**bare, **change})))
        for text in ("assert 2 == 0", "assert some_value", v7.WARNING.replace("home", "new")):
            self.assertFalse(lost_warning(old, warning_assertion(v7.failure(text))))
        flow = warning_repair()
        flow.before_step(5, v7.BUDGET, 0)
        v7.changed(flow, 6)
        observe(flow, bare, 7)
        first, second = flow.rounds
        self.assertTrue(first["warning_lost"])
        self.assertEqual(second["reason"], "warning_lost")
        self.assertEqual(first["signature"], second["signature"])
        self.assertEqual(flow.before_step(8, v7.BUDGET, 0).args["path"], "report.py")
        v7.changed(flow, 9)
        observe(flow, bare, 10)
        self.assertEqual(len(flow.rounds), 2)
        self.assertEqual(flow.rounds[-1]["stop"], "round_limit")

    def test_partial_revision_keeps_the_whole_original_target(self):
        flow = v7.workflow(behavior_target=v7.NODE)
        observe(flow, failures("left", "right"), 1)
        flow.phase = "edit"
        v7.changed(flow, 2)
        flow.phase = "verify"
        observe(flow, failures("right"), 3)
        self.assertEqual(flow.rounds[0]["partial"], dict(fixed=["left"], remaining=["right"]))
        self.assertIn("已修复", flow.guidance(v7.BUDGET, 0))
        v7.changed(flow, 4)
        self.assertEqual(flow.before_step(5, v7.BUDGET, 0).args, v7.TEST.args)
        observe(flow, failures("right"), 5)
        self.assertEqual(flow.rounds[1]["reason"], "partial_progress")
        v7.changed(flow, 6)
        self.assertEqual(flow.before_step(7, v7.BUDGET, 0).args, v7.TEST.args)
        observe(flow, failures("right"), 7)
        self.assertEqual(len(flow.rounds), 2)

    def test_partial_evidence_requires_same_set_and_no_new_crash(self):
        before = residual(failures("left", "right"))
        for bad in (failures("third"), failures("left","left"), dict(failures("right"), skipped=1),
                    dict(failures("right"), case_set_sha256="different"), dict(failures("right"), errors=1)):
            self.assertFalse(progress(before, residual(bad)))
        before["failures"]["right"] = "assert 1 == 2"
        self.assertIsNone(progress(before, residual(failures("right"))))


class BlankTests(unittest.TestCase):
    setUp = f.PhasedWorkflowTests.setUp
    run_fixture = f.PhasedWorkflowTests.run_fixture

    def test_one_format_retry_then_shared_fresh_decision(self):
        s, events, _, transport = self.run_fixture(
            [f.READ, f.replace(5, 6), f.TEST, blank, blank, f.replace(6, 12)],
            task=task(), workflow="phased")
        self.assertEqual(s["status"], "completed")
        self.assertEqual([x["kind"] for x in s["model_attempts"]][-3:], ["initial","parse","blank_recovery"])
        self.assertEqual([x["attempt"] for x in s["model_attempts"]][-3:], [1,2,1])
        self.assertEqual(s["model_attempts"][-1]["step"], s["model_attempts"][-2]["step"]+1)
        self.assertEqual(s["unknown_reserved_tokens"], 0)
        self.assertEqual(s["tokens"], dict(prompt=82, completion=34))
        self.assertEqual(sum(e["action"]["tool"] == "replace_text" for e in events), 2)
        self.assertIn("仅返回空白", transport.payloads[-2]["messages"][-1]["content"])
        self.assertIn("连续返回空白", transport.payloads[-1]["messages"][-1]["content"])
        self.assertEqual(s["workflow"]["request_failures"][0]["reserved_tokens"], 0)

    def test_stop_after_recovery_or_when_disabled(self):
        for enabled, last in ((True, blank), (True, disconnect), (False, None)):
            toy = ToyTask(toolset="repo-v2", protocol=dict(phased_features=dict(blank_recovery=enabled)))
            s, events, _, transport = self.run_fixture(
                [blank,blank]+([last] if last else []), task=toy, workflow="phased")
            self.assertEqual(len(transport.payloads), 2+int(enabled))
            self.assertEqual(s["status"], "policy_failed")
            self.assertFalse(events)

    def test_single_blank_and_mixed_errors_do_not_start_recovery(self):
        def malformed(_):
            return dict(choices=[dict(message=dict(content="not JSON"), finish_reason="stop")])
        for actions in ([blank, f.FINISH], [malformed, blank], [blank, malformed]):
            s, _, _, transport = self.run_fixture(actions, workflow="phased")
            self.assertEqual(s["workflow"]["request_failures"], [])
            self.assertEqual(len(transport.payloads), 2)
        # Seven steps admit the first decision, then six are reserved for verification.
        s, _, _, transport = self.run_fixture([blank,blank], workflow="phased", max_steps=7)
        self.assertEqual(len(transport.payloads), 2)
        self.assertEqual(s["workflow"]["request_failures"][0]["outcome"], "insufficient_room")

    def test_blank_recovery_withheld_when_reserve_is_too_small(self):
        for limits in (dict(max_total_tokens=63000), dict(budget_usd=".075", output_price=1.2)):
            # The first decision fits. The recovery byte bound plus the
            # verification floor would exceed the smaller test budget.
            with self.subTest(limits=limits):
                s, _, _, transport = self.run_fixture(
                    [blank, blank], workflow="phased",
                    policy_options=dict(max_tokens=1024, **limits))
                self.assertEqual(len(transport.payloads), 2)
                self.assertEqual(s["workflow"]["request_failures"][0]["outcome"], "withheld")
                self.assertEqual(s["actions"], 0)
                self.assertFalse(any(a["kind"] == "blank_recovery" for a in s["model_attempts"]))

    def test_blank_after_a_recovered_disconnect_cannot_claim_a_second_slot(self):
        s, history, _, transport = self.run_fixture([disconnect, f.READ, blank, blank], workflow="phased")
        self.assertEqual(len(history), 1)
        self.assertEqual(len(transport.payloads), 4)
        self.assertEqual(s["workflow"]["request_failures"][-1]["outcome"], "already_used")
        self.assertEqual(s["actions"], 1)


class CompactTests(unittest.TestCase):
    def test_packed_rows_preserve_exact_source_and_visible_coverage(self):
        llm = LLMPolicy("task", observation_limit=800)
        line = '    value = "中文|quote"  # trailing  '
        result = dict(path="file.py", start=1, end=50, total_lines=50,
                      lines=[dict(line=i,text=line) for i in range(1,51)])
        event = dict(step=1, action=dict(tool="read_lines",args=dict(path="file.py")),
                     observation=dict(ok=True, tool="read_lines", result=result))
        view=lambda on:llm.phased_view([event],compact=True,read_ranges=True,recovery=False,compact_evidence=on)
        normal, compact = view(False), view(True)
        self.assertEqual(normal.window.lines, compact.window.lines)
        self.assertIn("1|"+line, compact.recent)
        self.assertLess(len(compact.recent),len(normal.recent))
        self.assertIn("omitted",compact.recent)
        self.assertEqual(compact_read(dict(lines=[]), "x"), "x")
        self.assertEqual(result["lines"][0]["text"], line)
        self.assertEqual(json.loads(llm._observation_text(event["observation"]))["result"]["lines"][0]["text"],line)
