"""V7 controller tests with public-only, synthetic observations."""

import unittest

from agent_core.agent import Action, WorkflowBudget
from agent_core.diagnostics import SourceMemory, public_evidence, restored, signature
from agent_core.llm import LLMPolicy
from agent_core.workflow import PhasedWorkflow
from tools.handlers import _public_diagnostic
from tools.toolsets import specs_for


NODE = "tests/test_output.py::test_render"
TEST = Action("run_visible_tests", dict(paths=[NODE], timeout_seconds=60))
BUDGET = WorkflowBudget(24, 20, 800, 60)
WARNING = "AssertionError: /tmp/run-a/doc.rst:12: WARNING: unknown page home\nassert 1 == 0"
EXCEPTION = "AssertionError: Exception occurred:\nTypeError: invalid operand\n +  where 2 = " + "x"*1700


def failure(text, **overrides):
    case = dict(name="test_module.test_render", message=text[:1600], clipped=len(text)>1600,
                diagnostic=_public_diagnostic(text.split("\n +  where")[0], "test_module.test_render"))
    return {**dict(status="failed", failed=1, passed=0, collected=1, junit_case_records=1, returncode=1,
                   failure_cases=[case], case_set_sha256="set", command=["pytest", "--junitxml=x", NODE],
                   timeout_seconds=60), **overrides}


def workflow(**opts):
    return PhasedWorkflow(bool, 480000, 120, is_readable_file=bool, is_readable_path=bool,
                          visible_test_targets=[NODE], prioritize_visible_tests=True,
                          baseline_probe=True, enabled_specs=specs_for("repo-v2"), **opts)


def changed(flow, step, review=None):
    flow.observe(Action("edit_lines"), dict(ok=True, source_changes=["core.py"],
                                          python_review={"core.py": review or {}}), step, BUDGET)


class FailureTransitionTests(unittest.TestCase):
    def prepared(self, *, features=None, first=EXCEPTION):
        flow = workflow(features=features)
        self.assertEqual(flow.before_step(1, BUDGET, 0).args, TEST.args)
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 1, BUDGET)
        self.assertIsNone(flow.before_step(2, BUDGET, 0))
        flow.memory.remember("core.py", [{"line": 40, "text": 'warn("unknown page %s")'}])
        flow.memory.remember("other.py", [{"line": 2, "text": 'warn("unknown page %s")'}])
        flow.phase = "edit"
        changed(flow, 3, dict(start=10, end=12, delta=4))
        flow.phase = "verify"
        flow.observe(TEST, dict(ok=True, result=failure(first)), 4, BUDGET)
        changed(flow, 5, dict(start=22, end=23, delta=-1))
        return flow

    def test_return_to_original_failure_refreshes_stale_emitter(self):
        flow = self.prepared()
        self.assertFalse(signature(failure(EXCEPTION)))
        flow.observe(TEST, dict(ok=True, result=failure(WARNING.replace("run-a", "run-b"))), 6, BUDGET)
        first, second = flow.rounds
        self.assertTrue(first["restored_failure"])
        self.assertFalse(first["matched"])
        self.assertEqual(second["reason"], "restored_failure")
        self.assertEqual([x["path"] for x in second["locations"]], ["other.py"])
        self.assertEqual(second["candidates"][0]["line"], 43)
        read = flow.before_step(7, BUDGET, 0)
        self.assertEqual(read.args, dict(path="core.py", start=28, end=58))
        flow.observe(read, dict(ok=True, result=dict(path="core.py", lines=[
            {"line": 44, "text": 'logger.warning("unknown page %s")'}])), 7, BUDGET)
        self.assertTrue(second["refreshed"])
        self.assertEqual(second["locations"][0]["emit_line"], 44)
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        changed(flow, 8)
        self.assertEqual(flow.before_step(9, BUDGET, 0).args, TEST.args)
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 9, BUDGET)
        self.assertEqual(len(flow.rounds), 2)
        self.assertEqual(flow.rounds[-1]["stop"], "round_limit")

    def test_a1_without_a2_has_only_downstream_hit(self):
        flow = self.prepared(features={"refresh_locations":False})
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 6, BUDGET)
        self.assertEqual(flow.before_step(7, BUDGET, 0).args["path"], "other.py")

    def test_equal_emitters_after_repeat_prefer_unmodified_source(self):
        flow = self.prepared(first=WARNING)
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 6, BUDGET)
        self.assertEqual(flow.rounds[-1]["reason"], "repeat_diagnostic")
        self.assertEqual(flow.before_step(7, BUDGET, 0).args["path"], "other.py")

    def test_different_or_incomplete_evidence_stops(self):
        for variant in (dict(skipped=1), dict(errors=1), dict(timed_out=True), dict(collected=2),
                        dict(case_set_sha256="different"), dict(timeout_seconds=59),
                        dict(command=["pytest", "--junitxml=x", "test_two.py"]),
                        dict(failure_cases=[]), dict(returncode=2)):
            with self.subTest(variant=variant):
                flow = self.prepared()
                flow.observe(TEST, dict(ok=True, result=failure(WARNING, **variant)), 6, BUDGET)
                self.assertEqual(len(flow.rounds), 1)
        for text in (WARNING.replace("home","index"), WARNING.replace("1 ==", "2 =="),
                     WARNING + "\nWARNING: extra", "ValueError: unrelated"):
            flow = self.prepared()
            flow.observe(TEST, dict(ok=True,result=failure(text)), 6, BUDGET)
            self.assertEqual(len(flow.rounds), 1)
        flow = self.prepared()
        flow.rounds[0]["evidence"] = None
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 6, BUDGET)
        self.assertEqual(len(flow.rounds), 1)

    def test_never_infer_evidence_from_legacy_clips_or_mixed_errors(self):
        bad = failure(EXCEPTION)
        bad["failure_cases"][0].pop("diagnostic")
        self.assertIsNone(public_evidence(bad))
        for msg in ("x"*8200, "TypeError: x\nValueError: y", WARNING+"\nTypeError: x"):
            self.assertIsNone(public_evidence(failure(msg)))
        evidence = public_evidence(failure(WARNING))
        self.assertFalse(restored(evidence, evidence, evidence))

    def test_budget_and_ablation(self):
        self.assertIsNone(workflow(features={"restored_failure":False}).before_step(1, BUDGET, 0))
        flow = self.prepared()
        flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 6, WorkflowBudget(20, 2, 500, 60))
        self.assertEqual(len(flow.rounds), 1)
        self.assertTrue(flow.stop_reason)

    def test_missing_and_stale_hints_do_not_supply_current_text(self):
        memory = SourceMemory()
        memory.remember("a.py", [{"line": 7, "text": 'warn("unknown page %s")'}])
        memory.invalidate("a.py", 0, {})
        self.assertFalse(memory.current)
        self.assertFalse(memory.rank(signature(failure(WARNING)), {"a.py"}, lambda p:False))
        memory.remember("a.py", [{"line": 7, "text": "pass"}])
        self.assertFalse(memory.rank(signature(failure(WARNING)), {"a.py"}, bool))

    def test_related_sources_are_only_hints(self):
        flow = workflow()
        for path, text in (("x.py","def build_tree():"), ("y.py","return build_tree()")):
            flow.memory.remember(path, [{"line": 1, "text": text}])
        self.assertIn("build_tree", flow.guidance(BUDGET, 0))
        flow.features["related_sources"] = False
        self.assertNotIn("build_tree", flow.guidance(BUDGET, 0))

    def test_phase_specific_table_respects_remaining_quota(self):
        flow = self.prepared()
        flow.phase = "repair"
        flow.candidates.add("core.py")
        flow.repair_inspections.update(test=2, source=1, diff=1)
        offered = flow.prompt_tools(BUDGET, 0)
        policy = LLMPolicy(task="synthetic", toolset="repo-v2")
        prompt = policy.system_prompt(offered)
        for name in ("run_visible_tests", "show_diff", "search_text", "read_lines"):
            self.assertNotIn("- "+name+"(", prompt)
        self.assertIn("- replace_text(", prompt)
        self.assertIn("- read_lines(", policy.system_prompt())

    def test_review_only_once_before_forced_verification(self):
        flow = workflow()
        flow.phase = "edit"
        flow.read_sources.add("core.py")
        for i in [1,2,3]:
            changed(flow, i, dict(findings=[dict(detail="missing", line=3)]))
        self.assertEqual(flow.phase, "review")
        self.assertIsNone(flow.before_step(4, BUDGET, 0))
        act = Action("replace_text", {"path":"core.py","old":"a","new":"b"})
        self.assertIsNone(flow.reject(act, [], 6, BUDGET, 0))
        flow.observe(act, dict(ok=False, kind="tool"), 4, BUDGET)
        self.assertEqual(flow.before_step(5, BUDGET, 0).args, TEST.args)
        self.assertEqual(flow.phase, "verify")

    def test_defer_review_to_protect_visible_test(self):
        flow = workflow()
        flow.phase = "edit"
        flow.review_issues["core.py"] = [{"line":3}]
        flow._transition("verify", "edit_batch_limit")
        action = flow.before_step(5, WorkflowBudget(2,1,80,60), 0)
        self.assertEqual(action.args, TEST.args)
        self.assertTrue(flow.review_deferred)
