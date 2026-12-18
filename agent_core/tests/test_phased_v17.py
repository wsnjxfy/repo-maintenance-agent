"""Synthetic, public-only regressions for phased v17."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.llm import LLMPolicy
from agent_core.qualified import qualified_change
from agent_core.tests import test_phased_workflow as f
from agent_core.tests.test_phased_v7 import BUDGET, TEST, WARNING, failure, workflow
from agent_core.tests.test_phased_v10 import truncated
from agent_core.tests.test_phased_v12 import SITE, PAIR, observe
from agent_core.tests.test_phased_v15 import lines, ready


PATH = "lib/view.py"
SOURCE = """from ui import widgets as w
import base.tree as tree
def render():
    item = w.label(1)
    return item"""
CHANGE = dict(start=5, end=5, delta=0)
WRONG = "    return tree.label(2)"
ERROR = ('AssertionError: Exception occurred:\nFile "C:\\sandbox\\lib\\view.py", line 5, in render\n'
         "    return tree.label(2)\nAttributeError: module 'base.tree' has no attribute 'label'\nassert 2 == 0")


def edit(new=WRONG):
    return Action("replace_text", dict(path=PATH, old="    return item", new=new))


def check(source=SOURCE, action=None, **options):
    rows = dict(enumerate(source.splitlines(), 1))
    return qualified_change(action or edit(), PATH, rows, len(rows), dict(CHANGE, **options))


def written(**flags):
    flow = workflow(features=flags)
    flow.observe(TEST, dict(ok=True, result=failure(WARNING)), 1, BUDGET)
    data = dict(path=PATH, lines=lines(1, SOURCE), total_lines=5)
    flow.observe(Action("read_lines", dict(path=PATH)), dict(ok=True, result=data), 2, BUDGET)
    flow.phase = "edit"
    flow.observe(edit(), dict(ok=True, source_changes=[PATH], python_review={PATH: CHANGE}), 3, BUDGET)
    flow.steps_used = 4
    return flow


def repair(warning=WARNING, **flags):
    flow = written(**flags)
    flow.phase = "verify"
    flow.observe(TEST, dict(ok=True, result=failure(warning)), 4, BUDGET)
    flow.observe(Action("edit_lines"), dict(ok=True, source_changes=["entry.py"]), 5, BUDGET)
    return flow


def retest(flow, data=None, budget=BUDGET):
    flow.observe(TEST, dict(ok=True, result=data or failure(ERROR)), 6, budget)
    return flow


class QualifiedCallTests(unittest.TestCase):
    def test_imports_and_aliases_on_both_edits(self):
        for action in (edit(), Action("edit_lines", dict(path=PATH, start=5, end=5, new=WRONG))):
            self.assertEqual(check(action=action), dict(path=PATH, line=5, root="tree", module="base.tree",
                                                       provider="w", example=4, attr="label"))

    def test_ambiguity_and_rebinding(self):
        for suffix in ("tree = x", "def other(w): pass", "from other import *", "import base as tree",
                       "elsewhere.label(0)", "tree.label(1)", "class w: pass", "del w",
                       "match x:\n    case [tree]: pass"):
            self.assertIsNone(check(SOURCE+"\n"+suffix), suffix)

    def test_no_import_or_no_existing_provider(self):
        for source in (SOURCE.replace("w.label", "w.title"), SOURCE.replace("as w", "as other"),
                       SOURCE.replace("base.tree", "ui.widgets"), SOURCE.replace("import base.tree", "from . import a")):
            self.assertIsNone(check(source))

    def test_no_guess_from_comment_string_or_multiple_calls(self):
        for new in ("    return 'tree.label()'", "    return item  # tree.label(1)",
                    "    return w.label(2)", "    return tree.label(tree.label(1))"):
            self.assertIsNone(check(action=edit(new)))

    def test_whole_source_and_review_agree(self):
        for opts in (dict(start=6), dict(delta=1), dict(truncated=True), dict(findings=[{}])):
            self.assertIsNone(check(**opts))
        for source in (SOURCE + "\n#" + "x"*500, SOURCE + "\ninvalid!"):
            self.assertIsNone(check(source))
        rows = dict(enumerate(SOURCE.splitlines(), 1))
        self.assertIsNone(qualified_change(edit(), PATH, rows, 6, CHANGE))
        self.assertIsNone(qualified_change(edit(), PATH, rows, None, CHANGE))

    def test_only_one_advisory_after_a_returned_choice(self):
        flow = written()
        for _ in range(2):
            self.assertIn("w.label", flow.guidance(BUDGET, 0))
        flow.guidance_used()
        self.assertEqual(flow.summary()["qualified_calls"][0]["guidance_step"], 4)
        self.assertNotIn("核对调用来源", flow.guidance(BUDGET, 0))
        self.assertNotIn("核对调用来源", written(namespace_advice=False).guidance(BUDGET, 0))

    def test_unrelated_edit_retains_evidence_same_file_invalidates(self):
        flow = repair()
        self.assertIn(PATH, flow.qualified_calls)
        flow.observe(Action("revert_file"), dict(ok=True, source_changes=[PATH]), 6, BUDGET)
        self.assertNotIn(PATH, flow.qualified_calls)


class WarningExceptionTests(unittest.TestCase):
    def test_complete_detail_even_when_display_clipped_then_same_target(self):
        result = failure(ERROR+"\n +  where "+"x"*1800)
        self.assertTrue(result["failure_cases"][0]["clipped"])
        flow = retest(repair(namespace_advice=False), result)
        self.assertEqual(flow.rounds[1]["reason"], "warning_exception")
        read = flow.before_step(7, BUDGET, 0)
        self.assertEqual(read.args["path"], PATH)
        flow.observe(read, dict(ok=True, result=dict(path=PATH, lines=lines(5, WRONG))), 7, BUDGET)
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        self.assertIn("w.label", flow.guidance(BUDGET, 0))
        self.assertNotIn("create_file", flow.prompt_tools(BUDGET, 0))
        flow.observe(edit("    return w.label(2)"), dict(ok=True, source_changes=[PATH]), 8, BUDGET)
        self.assertEqual(flow.before_step(9, BUDGET, 0).args, TEST.args)
        flow.observe(TEST, dict(ok=True, result=failure(ERROR)), 9, BUDGET)
        self.assertEqual(len(flow.rounds), 2)

    def test_incomplete_or_different_diagnostic(self):
        for text in (ERROR.replace("line 5", "line 6"), ERROR.replace("base.tree", "base"),
                     ERROR.replace("label", "other"), ERROR.replace("lib\\view", "app\\view"),
                     ERROR.replace("assert 2 == 0", "assert False"), ERROR+"\nTypeError: extra"):
            self.assertEqual(len(retest(repair(), failure(text)).rounds), 1)

    def test_no_retry_for_changed_scope_or_case(self):
        for opts in (dict(case_set_sha256="changed"), dict(truncated=True), dict(timeout_seconds=20),
                     dict(command=["pytest", "--junitxml=x", "other.py"]), dict(command=[])):
            self.assertEqual(len(retest(repair(), failure(ERROR, **opts)).rounds), 1)
        result = failure(ERROR)
        result["failure_cases"][0]["name"] = "other"
        self.assertEqual(len(retest(repair(), result).rounds), 1)

    def test_requires_matching_warnings_feature_and_visible_source(self):
        denied = repair()
        denied.is_readable_file = lambda p: p != PATH
        for flow in (denied, repair(warning_exception=False), repair(warning_guard=False),
                     repair(warning=WARNING.replace("home", "index"))):
            self.assertEqual(len(retest(flow).rounds), 1)

    def test_reserve_and_permission_changes(self):
        for budget in (replace(BUDGET, remaining_actions=2), replace(BUDGET, remaining_steps=2),
                       replace(BUDGET, remaining_seconds=179)):
            self.assertEqual(len(retest(repair(), budget=budget).rounds), 1)
        flow = repair()
        def depleted(_):
            raise PolicyBudgetExceeded("no room")
        flow.check_reserve = depleted
        self.assertEqual(len(retest(flow).rounds), 1)

    def test_relocation_must_confirm_source(self):
        for path, text in ((PATH, "    return tree.other(2)"), ("else.py", WRONG), (PATH, "# tree.label(2)")):
            flow = retest(repair())
            read = flow.before_step(7, BUDGET, 0)
            flow.observe(read, dict(ok=True, result=dict(path=path, lines=lines(5, text))), 7, BUDGET)
            self.assertTrue(flow.stop_reason)


def after_read(**flags):
    flow = ready(**flags)
    flow.guidance(BUDGET, 0)
    flow.guidance_used()
    observe(flow, 8, "utils.py", lines(1, "pass"))
    flow.before_step(9, BUDGET, 0)
    return flow


def recovered(reason="timeout"):
    flow = after_read()
    flow.guidance(BUDGET, 0)
    attempt = dict(step=9, attempt=1, kind="initial", failure_kind=reason, timed_out=reason=="timeout")
    assert flow.request_failed(dict(step=9), attempt, TimeoutError(), BUDGET)
    assert flow.before_step(10, BUDGET, 0) is None
    return flow


class FirstEditTests(unittest.TestCase):
    def test_carry_true_chain_after_read(self):
        flow = after_read()
        hint = flow.guidance(BUDGET, 0)
        self.assertIn("优先完成首处修改", hint)
        self.assertIn("@dispatch(Base, Base)", hint)
        self.assertIn("solve", hint)
        self.assertIsNone(flow.first_edit_cap())
        flow.guidance_used()
        self.assertEqual(flow.consumer_checks["first_edit"]["read_step"], 8)
        flow.steps_used = 10
        self.assertNotIn("优先完成首处修改", flow.guidance(BUDGET, 0))

    def test_never_use_stale_or_disabled_evidence(self):
        for mode in ("revision", "pair", "permission", "site", "disabled"):
            flow = after_read(first_edit=mode!="disabled")
            if mode == "revision":
                flow.revision = 1
            elif mode == "pair":
                flow.source_lines[PAIR].pop(30)
            elif mode == "permission":
                flow.is_readable_file = lambda path: path != SITE
            elif mode == "site":
                flow.source_lines[SITE].pop(171)
            self.assertNotIn("优先完成首处修改", flow.guidance(BUDGET, 0))

    def test_read_without_returned_choice_is_insufficient(self):
        flow = ready()
        flow.guidance(BUDGET, 0)
        observe(flow, 8, "utils.py", lines(1, "pass"))
        flow.before_step(9, BUDGET, 0)
        self.assertNotIn("优先完成首处修改", flow.guidance(BUDGET, 0))

    def test_existing_recovery_only_and_one_bounded_edit(self):
        flow = recovered()
        self.assertIn("优先完成首处修改", flow.guidance(BUDGET, 0))
        self.assertIsNone(flow.first_edit_cap())
        flow.guidance_used()
        flow.request_failures[0]["outcome"] = "action_returned"
        flow.focused_reads = flow.read_limit - 1
        observe(flow, 10, "utils.py", lines(2, "pass"))
        flow.before_step(11, BUDGET, 0)
        self.assertEqual(flow.first_edit_cap(), 12288)
        self.assertFalse(flow.recover_request(11, BUDGET, dict(attempt=1, kind="initial"), "timeout"))
        self.assertEqual(flow.request_failures[-1]["outcome"], "already_used")
        flow.steps_used = 12
        self.assertIsNone(flow.first_edit_cap())

    def test_no_cap_for_connection_or_unused_read(self):
        for reason in ("timeout", "connection"):
            flow = recovered(reason)
            flow.request_failures[0]["outcome"] = "action_returned"
            if reason == "connection":
                observe(flow, 10, "utils.py", lines(2, "pass"))
            flow.before_step(11, BUDGET, 0)
            self.assertIsNone(flow.first_edit_cap())

    def test_cap_uses_edit_message_and_original_retry_guard(self):
        transport = f.FakeTransport([truncated, f.FINISH])
        policy = LLMPolicy("task", transport=transport, max_tokens=32768, max_total_tokens=480000)
        guards = []
        policy.next_action([], request_guard=lambda u,e: guards.append(e), first_edit_cap=12288)
        self.assertEqual([p["max_tokens"] for p in transport.payloads], [12288, 32768])
        self.assertIn("首处修改", transport.payloads[0]["messages"][-1]["content"])
        self.assertGreaterEqual(min(guards), 32768)
        self.assertEqual(policy.attempt_log[0]["first_edit_cap"], 12288)

    def test_no_extra_send_when_guard_rejects_retry(self):
        transport = f.FakeTransport([truncated, f.FINISH])
        policy = LLMPolicy("task", transport=transport, max_tokens=32768)
        def guard(used, estimate):
            if used:
                raise PolicyBudgetExceeded("reserved")
        with self.assertRaises(PolicyBudgetExceeded):
            policy.next_action([], request_guard=guard, first_edit_cap=12288)
        self.assertEqual(len(transport.payloads), 1)
