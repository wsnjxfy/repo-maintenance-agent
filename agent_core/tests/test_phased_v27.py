"""Synthetic public evidence only. Exercise fresh frames and the repeated repair budget."""
import unittest
from dataclasses import replace
from agent_core.agent import Action, WorkflowBudget
from agent_core.consumer import refreshed_caller
from agent_core.tests.test_phased_v7 import changed, failure, NODE
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE
from agent_core.tests.test_phased_v15 import ready, lines, CALLER
from agent_core.tests.test_phased_v21 import passing, challenge, EXTRA
from scripts.run_task import phased_budget

BIG = WorkflowBudget(180, 120, 7200, 180)


def correction(**features):
    f = passing(features=features)
    f.iterative = f.extended = True
    f.variant_limit = 8
    f.consumer = ready().consumer
    return f


def red(f, step=5, passed=0, exc="AttributeError", sha="same"):
    f.phase = "variants"
    a = f.before_step(step, BIG, 0)
    data = failure("AssertionError: a", command=["pytest","--junitxml=x",EXTRA],
                   case_set_sha256=sha, collected=2, junit_case_records=2,
                   passed=passed, failed=2-passed, timeout_seconds=180,
                   first_exception=dict(name="test_x[order]", exception=exc+": invalid value"))
    f.observe(a, dict(ok=True,result=data), step, BIG)


class IterationTests(unittest.TestCase):
    def test_profile_keeps_cost_time_and_token_limits(self):
        base, repair = map(phased_budget, ("extended-long", "extended-repair"))
        diff = {k:v for k,v in repair.items() if base.get(k)!=v}
        self.assertEqual(diff, dict(max_steps=180, max_actions=120))
        for n, active in ((120, True), (60, False)):
            f = challenge()
            f.max_total_tokens = 960000
            f.before_step(1, replace(BIG, remaining_actions=n), 0)
            self.assertEqual(f.iterative,active)
            self.assertEqual((f.round_limit, f.variant_limit), (6,8) if active else (2,3))

    def test_active_inspections_force_write_then_retest(self):
        f = correction(variant_checkpoint=False)
        red(f)
        self.assertEqual(f.before_step(6, BIG, 0).args["path"], EXTRA.split("::")[0])
        outer = f.before_step(7, BIG, 0)
        self.assertEqual(outer.args["path"], SITE)
        f.observe(outer,dict(ok=True,result=dict(path=SITE,lines=lines(172,CALLER))),7,BIG)
        self.assertEqual(f.variants[-1]["outer"]["call"],173)
        self.assertEqual(f.variants[-1]["inspections"],0)
        for i in (8,9,10):
            self.assertIsNone(f.before_step(i, BIG, 0))
            self.assertFalse(f.write_due)
            f.observe(Action("show_diff"),dict(ok=True,result={}),i,BIG)
        self.assertIsNone(f.before_step(11,BIG,0))
        self.assertTrue(f.write_due)
        self.assertIn("super().f",f.guidance(BIG,0))
        self.assertNotIn("show_diff",f.prompt_tools(BIG,0))
        self.assertNotIn("read_lines",f.prompt_tools(BIG,0))
        changed(f,11)
        self.assertEqual(f.before_step(12,BIG,0).args["paths"],[NODE])

    def test_same_counterexample_changed_error_reanchors(self):
        f = correction(variant_checkpoint=False)
        red(f)
        f.variant_read_step = 6
        f.revision += 1
        red(f,10,exc="TypeError")
        read = f.before_step(11,BIG,0)
        f.observe(read,dict(ok=True,result=dict(path=SITE,lines=lines(179,CALLER))),11,BIG)
        f.before_step(12,BIG,0)
        self.assertEqual(f.variants[-1]["inspection_limit"],1)
        self.assertIn("AttributeError、TypeError",f.guidance(BIG,0))
        self.assertIn("第 180 行",f.guidance(BIG,0))
        f.is_readable_file = lambda p:p!=SITE
        self.assertNotIn("第 180 行",f.guidance(BIG,0))

    def test_improved_candidate_gets_new_checkpoint(self):
        f = correction()
        red(f)
        f.before_step(6,BIG,0)
        f.revision += 1
        red(f,10,passed=1)
        self.assertEqual(f.before_step(11,BIG,0).args["paths"],list(f.regression_targets))
        self.assertEqual([c["step"] for c in f.checkpoint_history],[6,11])
        self.assertEqual(f.variants[-1]["delta"],1)

    def test_different_case_set_cannot_extend_repair(self):
        f = correction()
        red(f)
        f.correcting = False
        red(f,10,sha="new")
        self.assertEqual(f.phase,"regression")
        self.assertEqual(f.variants[-1]["outcome"],"invalid")

    def test_no_call_evidence_when_ambiguous_or_result_reassigned(self):
        caller = dict(path=SITE, function="f", line=170)
        for body in (CALLER+"\n"+CALLER, CALLER.replace("return solve", "answer = 0\n        return solve"),
                     CALLER.replace("super()", "helper"), CALLER.replace("solve(answer)", "solve(data)")):
            self.assertIsNone(refreshed_caller(caller,dict(path=SITE,lines=lines(172,body))))

    def test_six_primary_repairs_then_stop_on_same_complete_target(self):
        f = challenge()
        f.iterative = True
        f.round_limit = 6
        f.phase = "verify"
        f.revision = 1
        run_test(f,2,failure("AssertionError: unchanged"))
        for i in range(6):
            self.assertEqual(f.phase,"repair")
            changed(f,3+2*i)
            run_test(f,4+2*i,failure("AssertionError: unchanged"))
        self.assertEqual(f.rounds[-1]["stop"],"round_limit")
        self.assertEqual(len(f.rounds),6)
