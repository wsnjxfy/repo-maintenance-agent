"""Synthetic evidence, budget and repair boundaries. No benchmark assets."""
import unittest
from dataclasses import replace

from agent_core.agent import Action
from agent_core.repair import dispatch_lead
from agent_core.tests.test_phased_v7 import BUDGET, changed
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE, PAIR, observe, trace, pair, overload
from agent_core.tests.test_phased_v21 import challenge, passing, variant, EXTRA
from scripts.run_task import phased_budget
from tools.python_review import review


def located(**features):
    flow = challenge(features=features)
    run_test(flow, 1, trace())
    flow.before_step(2, BUDGET, 0)
    observe(flow, 2, SITE, [dict(line=50, text="    return obj.value()")])
    hit = dict(path="lib/rules/check.py", line=150, text="def other(x):")
    flow.observe(Action("search_text", dict(query="other")),
                 dict(ok=True, result=dict(matches=[hit])), 3, BUDGET)
    return flow


class DispatchTests(unittest.TestCase):
    def test_path_only_requires_read_before_search(self):
        flow = located()
        self.assertFalse(flow.consumer.get("query"))
        read = flow.before_step(4, BUDGET, 0)
        self.assertEqual(read.args, dict(path="lib/rules/check.py", start=1, end=61))
        observe(flow, 4, read.args["path"], overload("Base", 1))
        self.assertTrue(flow.consumer["lead_confirmed"])
        query = flow.before_step(5, BUDGET, 0)
        self.assertEqual(query.tool, "search_regex")
        hits = [dict(row, path=PAIR) for row in pair() if row["text"].startswith("@dispatch")]
        flow.observe(query, dict(ok=True, result=dict(matches=hits)), 5, BUDGET)
        self.assertEqual(flow.before_step(6, BUDGET, 0).args["path"], PAIR)

    def test_probe_header_does_not_hide_rules_later_in_same_source(self):
        flow = located()
        read = flow.before_step(4, BUDGET, 0)
        path = read.args["path"]
        observe(flow, 4, path, overload("Base", 1))
        query = flow.before_step(5, BUDGET, 0)
        hits = [dict(row, path=path, line=row["line"]+100) for row in pair()
                if row["text"].startswith("@dispatch")]
        flow.observe(query, dict(ok=True, result=dict(matches=hits)), 5, BUDGET)
        self.assertEqual(flow.before_step(6, BUDGET, 0).args["start"], 110)

    def test_no_registration_no_search(self):
        flow = located()
        read = flow.before_step(4, BUDGET, 0)
        observe(flow, 4, read.args["path"], [dict(line=1, text="def f(): pass")])
        self.assertFalse(flow.consumer["lead_confirmed"])
        self.assertIsNone(flow.before_step(5, BUDGET, 0))
        self.assertNotIn("lead", located(dispatch_probe=False).consumer)

    def test_ambiguous_unreadable_cached_or_unsafe(self):
        path = "lib/handlers/a.py"
        for files, allowed, known in (([path, "lib/handlers/b.py"], bool, {}),
                                      ([path], lambda p: False, {}), ([path], bool, {path:{1:""}}),
                                      (["../handlers/a.py"], bool, {})):
            self.assertIsNone(dispatch_lead(dict(files=files), known, allowed))

    def test_reserve_preempts_probe(self):
        flow = located()
        self.assertEqual(flow._write_windows(), (18, 16, 13))
        flow.before_step(4, replace(BUDGET, remaining_actions=18), 0)
        self.assertTrue(flow.write_due)
        self.assertNotIn("lead_step", flow.consumer)
        self.assertEqual(located(early_feedback=False)._write_windows(), (16, 13, 10))


class FeedbackTests(unittest.TestCase):
    def test_late_exception_available_without_pair_or_extra_action(self):
        flow = passing()
        variant(flow, first_exception=dict(name="test_late", exception="TypeError: invalid operand"))
        budget = replace(BUDGET, remaining_actions=5)
        self.assertIsNone(flow.before_step(6, budget, 0))
        self.assertIn("TypeError: invalid operand", flow.guidance(budget, 0))
        self.assertEqual(flow.variants[-1]["feedback_step"], 6)

    def test_template_before_write_without_pair(self):
        flow = passing()
        flow.consumer = located().consumer
        variant(flow)
        read = flow.before_step(6, replace(BUDGET, remaining_actions=6), 0)
        self.assertEqual(read.args["path"], EXTRA.split("::")[0])

    def test_invalid_or_disabled_feedback(self):
        for features, opts in (({}, dict(command=[])), (dict(early_feedback=False), {})):
            flow = passing(features=features)
            variant(flow, first_exception=dict(name="test_invalid", exception="TypeError: invalid"), **opts)
            self.assertFalse(flow.variant_brief)

    def test_name_review_after_previous_review(self):
        flow = passing()
        variant(flow)
        flow.review_attempt = dict(step=2)
        flow.last_request_estimate = 10000
        changed(flow, 7, dict(start=1, end=1, delta=0, truncated=False, findings=[
            dict(kind="unbound_runtime_name", detail="Missing", line=1)]))
        self.assertEqual(flow.runtime_review["prior"]["step"], 2)
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        self.assertEqual(flow.phase, "review")
        self.assertIn("Missing", flow.guidance(BUDGET, 0))

    def test_unchanged_cost_and_time(self):
        base, wide = map(phased_budget, ("standard", "extended"))
        for name in ("max_actions", "max_steps", "max_total_tokens"):
            self.assertEqual(wide[name], 2 * base[name])
        for name in ("wall_time_seconds", "budget_usd", "max_tokens"):
            self.assertEqual(wide[name], base[name])
        flow = challenge()
        flow.max_total_tokens = wide["max_total_tokens"]
        flow.before_step(1, replace(BUDGET, remaining_actions=60, remaining_steps=80), 0)
        self.assertTrue(flow.extended)
        flow.read_sources.update(["a.py", "b.py"])
        flow._expand(2)
        self.assertEqual((flow.locate_actions, flow.read_limit), (26, 12))


class NameTests(unittest.TestCase):
    def test_missing_call_or_type_despite_unrelated_local_import(self):
        for expression in (b"Missing(x)", b"isinstance(x, (str, Missing))", b"issubclass(x, Missing)"):
            code = b"def g():\n from a import Missing\ndef f(x):\n return " + expression
            findings = review(b"", b"", code)["findings"]
            self.assertEqual([x["kind"] for x in findings], ["unbound_runtime_name"])
            self.assertFalse(review(b"", b"", code, bare_names=False)["findings"])
            self.assertFalse(review(code, code, code+b"\n")["findings"])

    def test_alias_builtin_wildcard_local_parameter_and_closure(self):
        for code in (b"from a import T as Type\ndef f(x): return Type(x)",
                     b"def f(x): return str(x)", b"from a import *\ndef f(x): return Type(x)",
                     b"def f(x):\n from a import Type\n return Type(x)",
                     b"def f(Type): return Type(1)", b"def f(Type):\n def g(): return Type(1)"):
            self.assertFalse(review(b"", b"", code)["findings"], code)
