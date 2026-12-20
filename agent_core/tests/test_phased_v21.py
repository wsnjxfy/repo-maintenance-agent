"""Public observations, deterministic budget transitions and separate challenge checks."""

from dataclasses import replace
import unittest

from agent_core.agent import Action
from agent_core.context import ReadWindow
from agent_core.evidence import excerpts, unused_helpers
from agent_core.indexing import text_class_search
from agent_core.tests.test_phased_v7 import BUDGET, NODE, TEST, changed, failure, workflow
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE, PAIR, observe, overload, pair, trace
from agent_core.tests.test_phased_v15 import BODY, lines, ready
from agent_core.workflow import PhasedWorkflow
from tools.toolsets import specs_for


class RecallTests(unittest.TestCase):
    def test_from_old_window_only(self):
        flow = ready()
        flow.window = ReadWindow()
        msg = flow.guidance(BUDGET, 0)
        self.assertIn("170|        answer = super().f(data)", msg)
        self.assertIn("50|        elif obj.value():", msg)
        self.assertIn(PAIR, flow.recalled[8])
        flow.window.add(dict(path=SITE, lines=lines(169, "def f():\n    pass")), 8)
        text, spans = excerpts(flow.source_lines, bool, flow.window, flow.consumer, None)
        self.assertNotIn("170|", text)
        self.assertIn("50|", text)

    def test_invalidation_and_permissions(self):
        flow = ready()
        flow.phase = "edit"
        flow.window = ReadWindow()
        flow.observe(Action("edit_lines"), dict(ok=True,source_changes=[SITE]), 9, BUDGET)
        self.assertNotIn("170|", flow.guidance(BUDGET, 0))
        flow.is_readable_file = lambda _: False
        self.assertFalse(excerpts(flow.source_lines, flow._location_allowed, flow.window, flow.consumer, None)[0])

    def test_budget_and_clipping(self):
        sources = {f"m{n}.py": {1: "def f():", 2: "X"*500, 3: "    run()"} for n in range(10)}
        msg, spans = excerpts(sources, bool, None, None, None, limit=60)
        self.assertLessEqual(len(msg), 60)
        self.assertNotIn("XXX", msg)
        self.assertGreater(len(spans), 1)

    def test_independent_disable(self):
        flow = ready(source_recall=False)
        flow.window = ReadWindow()
        self.assertNotIn("已读源码节选", flow.guidance(BUDGET, 0))
        self.assertFalse(flow.recalled)


def early(features=None, rows=None):
    flow = workflow(behavior_target=NODE, features=features)
    run_test(flow, 1, trace())
    step = flow.before_step(2, BUDGET, 0)
    observe(flow, 2, step.args["path"], lines(46, BODY))
    observe(flow, 3, PAIR, rows or pair()+overload("Base",28))
    query = flow.before_step(4, BUDGET, 0)
    hits = [dict(row, path=PAIR) for row in pair() if row["text"].startswith("@dispatch")]
    flow.observe(query, dict(ok=True, result=dict(matches=hits)), 4, BUDGET)
    flow.last_request_estimate = 10000
    return flow


class RediscoveryTests(unittest.TestCase):
    def test_manual_read_before_query(self):
        flow = early()
        self.assertEqual(flow.consumer["cached_rule_step"], 4)
        self.assertEqual(flow.consumer["unresolved"]["line"], 30)
        self.assertEqual(flow.before_step(5, BUDGET, 0).args["path"], SITE)

    def test_segments_and_ambiguity(self):
        flow = early(rows=pair())
        self.assertNotIn("unresolved", flow.consumer)
        observe(flow, 5, PAIR, overload("Base", 28))
        self.assertIn("unresolved", flow.consumer)
        observe(flow, 6, PAIR, overload("Other",32))
        self.assertNotIn("unresolved", flow.consumer)

    def test_stale_and_switched_off(self):
        for flow in (early(dict(observed_rules=False)),early(dict(fallback_review=False))):
            self.assertNotIn("unresolved", flow.consumer)
        flow = early(rows=pair())
        flow.memory.invalidate(PAIR, 0, {})
        observe(flow, 5, PAIR, overload("Base", 28))
        self.assertNotIn("unresolved", flow.consumer)

    def test_capture_reserves_verification(self):
        flow = early()
        self.assertIsNone(flow.before_step(5, replace(BUDGET, remaining_actions=4), 0))


class MultiFileTests(unittest.TestCase):
    def test_simple_and_expanded(self):
        flow = workflow()
        observe(flow,1,"a.py",lines(1,"pass"))
        self.assertEqual(flow.read_limit,2)
        observe(flow,2,"b.py",lines(1,"pass"))
        self.assertEqual((flow.read_limit, flow.edit_limit, flow.locate_actions, flow.locate_tokens),
                         (8,8,20,200000))
        flow.phase = "edit"
        for step in range(3,10):
            changed(flow, step)
            self.assertEqual(flow.phase,"edit")
        changed(flow,10)
        self.assertEqual(flow.phase,"verify")

    def test_disabled(self):
        flow = ready(multi_file=False)
        self.assertEqual((flow.read_limit, flow.edit_limit, flow.locate_actions, flow.locate_tokens),
                         (2,3,12,100000))

    def test_search_budget(self):
        flow = ready()
        flow.phase = "edit"
        action = Action("search_text",dict(query="test"))
        for step in range(8,11):
            self.assertIsNone(flow.reject(action, [], 6, BUDGET, 0))
            flow.observe(action, dict(ok=True, result=dict(matches=[])), step, BUDGET)
        self.assertNotIn("search_text",flow.prompt_tools(BUDGET,0))
        self.assertTrue(flow.reject(action, [], 6, BUDGET, 0))

    def test_recovery_keeps_new_paths_open(self):
        flow = early()
        self.assertTrue(flow.recover_request(5,BUDGET,dict(attempt=1,kind="initial"),"connection"))
        self.assertFalse(flow.focused)
        self.assertIn("find_symbol", flow.prompt_tools(BUDGET,0))

    def test_fixed_total_reserve(self):
        flow = ready()
        flow.phase = "edit"
        changed(flow,8)
        flow.before_step(9,replace(BUDGET,remaining_actions=6),0)
        self.assertEqual(flow.phase,"verify")


class SelectorTests(unittest.TestCase):
    def test_unique_class(self):
        result = dict(total=1,matches=[dict(path="lib/p.py",text="class Model(Base):")])
        query = dict(path="lib",query="class Model")
        search = text_class_search(("Model","columns"),query,result,bool)
        self.assertIn("columns",search.args["pattern"])
        for bad in (dict(total=2),dict(truncated=True),
                    dict(matches=[dict(path="lib/p.py",text="# class Model(Base)")])):
            self.assertIsNone(text_class_search(("Model","columns"),query,dict(result,**bad),bool))
        self.assertIsNone(text_class_search(("Model","columns"),query,result,lambda _:False))

    def test_missing_use_on_known_module(self):
        old = "def original(): return 1"
        new = "def _unused(): return 1\n"+old
        action = Action("replace_text",dict(path=SITE,old=old,new=new))
        review = dict(start=1,end=0,delta=1,truncated=False)
        self.assertEqual(unused_helpers(action,SITE,{1:old},1,review),["_unused"])
        self.assertFalse(unused_helpers(action,SITE,{1:old},2,review))
        action.args.update(new="def _unused(): return 1\ndef original(): return _unused()")
        self.assertFalse(unused_helpers(action,SITE,{1:old},1,dict(review,end=1)))


EXTRA = "tests/test_more.py::test_generated"
REG = "tests/test_output.py"


def challenge(**overrides):
    args = dict(is_readable_file=bool, is_readable_path=bool, visible_test_targets=[NODE],
                prioritize_visible_tests=True, behavior_target=NODE, baseline_probe=True,
                enabled_specs=specs_for("repo-v2"), variant_target=EXTRA, regression_targets=[REG])
    return PhasedWorkflow(lambda path:not path.startswith("tests/"),480000,120,**dict(args,**overrides))


def passing(**opts):
    flow = challenge(**opts)
    run_test(flow, 1, failure("AssertionError: sample"))
    observe(flow, 2, SITE, lines(1,"def f(): return 1"))
    flow.phase = "edit"
    changed(flow,3)
    flow.phase = "verify"
    run_test(flow,4,failure("",status="passed",passed=1,failed=0,returncode=0,failure_cases=[]))
    return flow


def variant(flow, step=5, **overrides):
    request = flow.before_step(step,BUDGET,0)
    assert request.args["paths"] == [EXTRA]
    result = failure("AssertionError: differing outputs",command=["pytest","--junitxml=x",EXTRA],
                     case_set_sha256="variants")
    flow.observe(request,dict(ok=True,result=dict(result,**overrides)),step,BUDGET)


class ChallengeTests(unittest.TestCase):
    def test_derived_target_is_optional_and_protected(self):
        self.assertEqual(passing(features=dict(generated_cases=False)).phase,"regression")
        for value in (NODE,"src/test_x.py::test_generated","../tests/test_y.py::test_z"):
            with self.assertRaises(ValueError):
                challenge(variant_target=value)

    def test_success_and_independent_identity(self):
        flow = passing()
        self.assertEqual(flow.phase,"variants")
        variant(flow,status="passed",passed=1,failed=0,returncode=0,failure_cases=[])
        self.assertEqual(flow.variants[-1]["outcome"],"passed")
        self.assertEqual(flow.phase,"regression")
        self.assertEqual(len(flow.test_history),2)
        self.assertEqual(flow.test_args["paths"],[NODE])

    def test_one_correction_then_recheck(self):
        flow = passing(features=dict(variant_feedback=False))
        variant(flow)
        self.assertTrue(flow.correcting)
        self.assertIn("公开变体失败",flow.guidance(BUDGET,0))
        changed(flow,6)
        self.assertEqual(flow.phase,"verify")
        self.assertEqual(flow.before_step(7,BUDGET,0).args["paths"],[NODE])
        run_test(flow,7,failure("",status="passed",passed=1,failed=0,returncode=0,failure_cases=[]))
        variant(flow,8)
        self.assertEqual(flow.phase,"regression")
        self.assertEqual(flow.first_test_step,4)

    def test_incomplete_or_wrong_target_no_retry(self):
        for kwargs in (dict(skipped=1),dict(command=[]),dict(collected=6),
                       dict(command=["pytest","--junitxml=x",NODE]), dict(case_set_sha256=None)):
            flow = passing()
            variant(flow,**kwargs)
            self.assertEqual(flow.variants[0]["outcome"],"invalid")
            self.assertEqual(flow.phase,"regression")

    def test_reserve_and_permission(self):
        for denied in (False,True):
            flow = passing(features=dict(reserve_variants=False))
            if denied:
                flow.is_readable_file=lambda p: "test_more" not in p
            budget=BUDGET if denied else replace(BUDGET,remaining_actions=2)
            self.assertEqual(flow.before_step(5,budget,0).args["paths"],[REG])
            self.assertEqual(flow.variants[0]["outcome"],"withheld")

    def test_decline_continues_regression_without_duplicate_primary(self):
        flow = passing()
        variant(flow)
        self.assertTrue(flow.reject(TEST, [], 6, BUDGET, 0))
        self.assertFalse(flow.correcting)
        self.assertEqual(flow.before_step(7,BUDGET,0).args["paths"],[REG])

    def test_changed_case_set_cannot_confirm_correction(self):
        flow = passing()
        variant(flow)
        changed(flow,6)
        run_test(flow,7,failure("",status="passed",passed=1,failed=0,returncode=0,failure_cases=[]))
        variant(flow,8,status="passed",passed=1,failed=0,returncode=0,case_set_sha256="changed")
        self.assertEqual(flow.variants[-1]["outcome"],"invalid")

    def test_late_edit_retains_full_cap(self):
        flow = early()
        flow.location_actions = 12
        history = [dict(action=dict(tool="read_lines"), observation=dict(ok=True))]
        self.assertIsNone(flow.inspection_cap(history, ["read_lines", "replace_text"]))

    def test_original_failure_goes_to_repair(self):
        flow = challenge()
        flow.phase = "verify"
        run_test(flow,1,failure("AssertionError: before variants"))
        self.assertEqual(flow.phase,"repair")
        self.assertEqual(flow.variants,[])

