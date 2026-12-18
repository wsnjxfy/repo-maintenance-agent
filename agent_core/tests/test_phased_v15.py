"""Use only synthetic public stack frames and method bodies."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.consumer import consumer_chain, local_guard, probe_methods, uncovered_conversion
from agent_core.tests.test_phased_v7 import BUDGET, NODE, TEST
from agent_core.tests.test_phased_v12 import SITE, PAIR, prepared, observe


BODY = """    def f(self, data):
        obj = data.left - data.right
        if ready:
            return fast(data)
        elif obj.value():
            return True
        if pending:
            obj = data.left - data.right
            answer = solve(obj, symbol)
            return answer"""
CALLER = """    def f(self, data):
        answer = super().f(data)
        return solve(answer)"""
OLD = "        elif obj.value():"
NEW = "        elif isinstance(obj, Scalar) and obj.value():"
TASK = ">>> item = Node(a)\n>>> item.convert(Box)\n>>> item.accept(other)"
PROBE = NODE.partition("::")[0]


def lines(first, body):
    return [dict(line=i, text=s) for i,s in enumerate(body.splitlines(), first)]


def example(body="def test_output():\n    assert item.accept(other)", **opts):
    rows = lines(1, body)
    return dict(dict(path=PROBE, lines=rows, total_lines=len(rows), truncated=False), **opts)


def ready(body=BODY, caller=CALLER, **flags):
    flow = prepared(**flags)
    # Re-observe the failing line in this fixture's conditional rather than the v12 return.
    flow.consumer["read_ok"] = False
    observe(flow, 6, SITE, lines(46, body))
    observe(flow, 7, SITE, lines(169, caller))
    flow.focused = True
    flow.steps_used = 8
    flow.last_request_estimate = 34000
    return flow


def edit(new=NEW, path=SITE):
    return Action("replace_text", dict(path=path, old=OLD, new=new))


def ask(flow, action=None, budget=BUDGET, used=0):
    return flow.reject(action or edit(), [], 6, budget, used)


def accept(flow, ok=True, change=None):
    flow.observe(edit(), dict(ok=ok, source_changes=[SITE], python_review={
        SITE: change if change is not None else dict(start=50, end=50, delta=0)}), flow.steps_used, BUDGET)


class ConsumerChainTests(unittest.TestCase):
    def test_scoped_recomputation_and_super_call(self):
        flow = ready()
        hint = flow.guidance(BUDGET, 0)
        for word in ("追踪后续用途", "第 50 行", "第 53 行", "第 54 行", "solve", "第 170 行", "第 171 行",
                     "先化简再代入", "先代入再化简", "普通算术"):
            self.assertIn(word, hint)
        self.assertNotIn("chain", flow.consumer_checks)
        flow.guidance_used()
        self.assertEqual(flow.summary()["consumer_checks"]["chain"]["guidance_step"], 8)
        self.assertNotIn("追踪后续用途", flow.guidance(BUDGET, 0))

    def test_unrelated_or_rebound_values(self):
        for body in (BODY.replace("solve(obj", "solve(another"),
                     BODY.replace("obj = data.left", "obj = other.left", 1),
                     BODY.replace("if pending:", "data = unrelated\n        if pending:"),
                     BODY.replace("if pending:", "obj = other\n        if pending:"),
                     BODY.replace("if pending:", "def inner():"),
                     BODY.replace("solve(obj, symbol)", "solve(obj,"),
                     BODY.replace("solve(obj, symbol)", "lambda obj: solve(obj, symbol)")):
            self.assertNotIn("追踪后续用途", ready(body).guidance(BUDGET, 0))

    def test_only_verified_immediate_super_call(self):
        for other in (CALLER.replace("super()", "factory()"), CALLER.replace(".f(", ".other("),
                      CALLER.replace("def f", "def other"), CALLER.splitlines()[0]):
            self.assertNotIn("追踪后续用途", ready(caller=other).guidance(BUDGET, 0))

    def test_outer_result_needs_an_observed_use_without_rebinding(self):
        for other in ("return answer", "return solve(another)", "return solve(", "return reduce(answer)",
                      "answer = other\n        return solve(answer)"):
            flow = ready(caller=CALLER.replace("return solve(answer)",other))
            self.assertIsNone(ask(flow))
        caller = CALLER.replace("return solve(answer)", "result = solve(\n            answer.convert(), x)")
        self.assertIn("第 171 行", ready(caller=caller).guidance(BUDGET,0))

    def test_enclosed_or_protected_later_use_is_not_challenged(self):
        for body in (BODY.replace("if pending:", "    if pending:").replace(
                     "            obj = data", "                obj = data").replace(
                     "            answer =", "                answer =").replace(
                     "            return answer", "                return answer"),
                     BODY.replace("if pending:", "if isinstance(obj, Scalar):")):
            self.assertIsNone(ask(ready(body)))

    def test_missing_lines_invalidation_and_permissions(self):
        for path, number in ((SITE, 52), (SITE, 170), (SITE, 46), (PAIR, 30)):
            flow = ready()
            flow.source_lines[path].pop(number)
            self.assertNotIn("追踪后续用途", flow.guidance(BUDGET, 0))
            self.assertIsNone(ask(flow))
        for path in (SITE, PAIR):
            flow = ready()
            flow.is_readable_file = lambda p: p != path
            self.assertNotIn("追踪后续用途", flow.guidance(BUDGET, 0))
            self.assertIsNone(ask(flow))

    def test_chain_switch_is_independent_of_hold(self):
        flow = ready(consumer_chain=False)
        self.assertNotIn("追踪后续用途", flow.guidance(BUDGET, 0))
        self.assertIn("暂缓写入一次", ask(flow))
        flow = ready(guard_review=False)
        self.assertIn("追踪后续用途", flow.guidance(BUDGET, 0))
        self.assertIsNone(ask(flow))


class GuardReviewTests(unittest.TestCase):
    def test_all_edit_forms_single_hold_and_override(self):
        patch = f"--- a/{SITE}\n+++ b/{SITE}\n@@ -50 +50 @@\n-{OLD}\n+{NEW}\n"
        for action in (edit(), Action("edit_lines",dict(path=SITE,start=50,end=50,new=NEW)),
                       Action("apply_patch",dict(patch=patch)), edit(NEW.replace("isinstance(obj, Scalar)",
                                                                               "hasattr(obj, 'value')"))):
            flow = ready()
            self.assertIn("暂缓写入一次", ask(flow, action))
            self.assertEqual((flow.phase,flow.revision), ("locate",0))
            flow.steps_used += 1
            self.assertIsNone(ask(flow, action))
            self.assertEqual((flow.phase,len(flow.blocked_edits)), ("edit",1))

    def test_not_a_blanket_guard_ban(self):
        for action in (edit(path=PAIR), edit(NEW.replace("obj, Scalar", "other, Scalar")),
                       edit(NEW.replace(" and ", " or ")), edit(NEW.replace("obj.value()", "other.value()")),
                       edit(NEW+"\n            return pending"), edit("        elif ready:"),
                       Action("edit_lines", dict(path=SITE, start=49,end=50,new=NEW))):
            self.assertIsNone(ask(ready(), action))

    def test_ambiguous_patch_is_left_to_handler(self):
        flow = ready()
        chain = consumer_chain(flow.consumer, flow.source_lines, bool)
        for patch in ("@@", f"--- a/{SITE}\n+++ b/{SITE}\n@@ -40 +40 @@\n-{OLD}\n+{NEW}\n"):
            self.assertFalse(local_guard(Action("apply_patch",dict(patch=patch)), chain, flow.source_lines))

    def test_no_hold_without_verification_reserve(self):
        for options in (dict(remaining_steps=8),dict(remaining_actions=7),dict(remaining_seconds=400)):
            flow = ready()
            self.assertIsNone(ask(flow,budget=replace(BUDGET,**options)))
            self.assertFalse(flow.consumer_checks["guard"]["held"])
        flow = ready()
        self.assertIsNone(ask(flow,used=440000))
        flow = ready()
        def depleted(_):
            raise PolicyBudgetExceeded
        flow.check_reserve = depleted
        self.assertIsNone(ask(flow))
        self.assertFalse(flow.blocked_edits)

    def test_repair_recovery_or_later_revision_not_held(self):
        for mode in ("repair", "recovery", "edited"):
            flow = ready()
            if mode == "repair":
                flow.phase = "repair"
                flow.rounds = [dict(warning=None)]
            elif mode == "recovery":
                flow.recovery_step = flow.steps_used
            else:
                flow.revision = 1
            self.assertIsNone(ask(flow))
            self.assertFalse(flow.blocked_edits)

    def test_successful_matching_write_required_and_reedit_invalidates(self):
        for ok, change in ((False, None), (True, dict(start=51,end=51,delta=0)), (True, None)):
            flow = ready()
            self.assertTrue(ask(flow))
            flow.steps_used += 1
            self.assertIsNone(ask(flow))
            accept(flow,ok,change)
            self.assertEqual("guard_written" in flow.consumer_checks, ok and not change)
            flow.steps_used += 1
            accept(flow)
            self.assertNotIn("guard_written", flow.consumer_checks)

    def test_residual_requires_same_case_and_new_assertion(self):
        for error, same, matched in (("assert result", True, True), ("assert result", False, False),
                                     ("NameError: obj", True, False)):
            flow = ready()
            ask(flow)
            flow.steps_used += 1
            self.assertIsNone(ask(flow))
            accept(flow)
            case = flow.consumer["case"] if same else "other"
            flow.test_args = TEST.args
            flow.phase = "repair"
            flow.rounds = [dict(failure_revision=1,execution_confirmed=True,failure_step=10,
                                failures=dict(failures={case:error}),partial=dict(remaining=[case]))]
            self.assertEqual("复核剩余断言" in flow._consumer_advice(""),matched)
            flow.guidance_used()
            self.assertNotIn("复核剩余断言",flow._consumer_advice(""))


class ExampleCoverageTests(unittest.TestCase):
    def test_direct_example_and_complete_public_file(self):
        flow = ready()
        flow.observe(Action("read_lines",dict(path=PROBE)),dict(ok=True,result=example()),8,BUDGET)
        self.assertIn("题面还展示 .convert(Box)",flow.guidance(BUDGET,0,task=TASK))
        flow.guidance_used()
        self.assertNotIn("核对题面转换",flow.guidance(BUDGET,0,task=TASK))

    def test_no_inference_from_partial_or_invalid_python(self):
        for result in (example(truncated=True),example(total_lines=30),example("def broken("),
                       example(lines=[dict(line=2,text="pass")],total_lines=1)):
            self.assertIsNone(probe_methods(result))

    def test_indirect_ambiguous_or_present_method(self):
        for text in (">>> item.convert(other)",">>> item.convert(Box())",">>> item.convert(Alias)",
                     "item.convert(Box)", TASK+"\n>>> item.render(Box)",">>> item.convert(Box); extra()"):
            self.assertIsNone(uncovered_conversion(text,["Box"],set()))
        methods = probe_methods(example("def f(): return item.convert(Other)"))
        self.assertIsNone(uncovered_conversion(TASK,["Box"],methods))

    def test_other_file_disabled_or_permission_revoked(self):
        for mode in ("different", "disabled", "denied"):
            flow = ready(example_coverage=mode!="disabled")
            path = "tests/other.py" if mode=="different" else PROBE
            flow.observe(Action("read_lines",dict(path=path)),dict(ok=True,result=example(path=path)),8,BUDGET)
            if mode=="denied":
                flow.is_readable_file = lambda p:p!=PROBE
            self.assertNotIn("核对题面转换",flow.guidance(BUDGET,0,task=TASK))
