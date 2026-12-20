"""Use only synthetic public failures and locally observed Python snippets."""

from dataclasses import replace
import unittest

from agent_core.agent import Action, PolicyBudgetExceeded
from agent_core.boundaries import caller_excerpt, iteration_risk, lookup_context, type_boundary
from agent_core.tests.test_phased_v7 import BUDGET, WARNING, TEST, changed, failure, workflow
from agent_core.tests.test_phased_v11 import run_test
from agent_core.tests.test_phased_v12 import SITE, observe
from agent_core.tests.test_phased_v15 import CALLER, lines, ready


def unpaired(**flags):
    flow = ready(caller="", **flags)
    for key in ("pair", "query", "pair_step", "handlers", "unresolved", "rules", "search_step"):
        flow.consumer.pop(key, None)
    return flow


def captured():
    flow = unpaired()
    request = flow.before_step(8, BUDGET, 0)
    assert request and request.args["path"] == SITE
    observe(flow, 8, SITE, lines(169, CALLER))
    assert flow.before_step(9, BUDGET, 0) is None
    return flow


class CallerFallbackTests(unittest.TestCase):
    def test_existing_read_quota_and_real_anchor(self):
        flow = captured()
        self.assertEqual(flow.focused_reads, 1)
        self.assertTrue(flow.consumer["standalone_capture"])
        hint = flow.guidance(BUDGET, 0)
        self.assertIn("核实上层后续运算", hint)
        self.assertIn(CALLER, hint)
        self.assertNotIn("standalone", flow.consumer_checks)
        flow.guidance_used()
        self.assertEqual(flow.consumer_checks["standalone"]["guidance_step"], 9)

    def test_cannot_bypass_existing_but_stale_pair(self):
        flow = ready(caller="")
        flow.source_lines.pop(flow.consumer["pair"]["path"])
        self.assertIsNone(flow.before_step(8, BUDGET, 0))

    def test_requires_matching_frame_and_current_permission(self):
        for mode in ("statement", "permission", "delta", "already_seen"):
            flow = unpaired()
            if mode == "statement":
                flow.source_lines[SITE][50] = "pass"
            elif mode == "permission":
                flow.is_readable_file = lambda p: False
            elif mode == "delta":
                flow.source_lines[SITE].pop(53)
            else:
                flow.source_lines[SITE][170] = "pass"
            self.assertIsNone(flow.before_step(8, BUDGET, 0))

    def test_disabled_or_exhausted(self):
        for flow in (unpaired(caller_fallback=False), unpaired(consumer_chain=False),
                     unpaired(caller_capture=False), unpaired(caller_hint=False)):
            self.assertIsNone(flow.before_step(8, BUDGET, 0))
        flow = unpaired()
        flow.focused_reads = flow.read_limit
        self.assertIsNone(flow.before_step(8, BUDGET, 0))
        self.assertIsNone(unpaired().before_step(8, BUDGET, 470000))

    def test_missing_caller_and_no_duplicate_read(self):
        flow = unpaired()
        flow.observe(flow.before_step(8, BUDGET, 0), dict(ok=False), 8, BUDGET)
        self.assertIsNone(flow.before_step(9, BUDGET, 0))
        self.assertNotIn("核实上层后续运算", flow.guidance(BUDGET, 0))
        self.assertFalse(caller_excerpt(dict(caller=5, caller_use=7), {5:"pass", 7:"pass"}))

    def test_only_same_remaining_case_can_restore_chain(self):
        flow = captured()
        flow.phase, flow.revision = "repair", 1
        flow.test_args = flow.baseline["target"]
        case = flow.consumer["case"]
        repair = dict(trace=dict(case=case, frames=[flow.consumer["frame"]], kind="AttributeError"),
                      partial=dict(remaining=[case]), execution_confirmed=True, failure_revision=1)
        flow.rounds = [repair]
        self.assertIn(CALLER, flow._standalone_advice(""))
        for options in (dict(execution_confirmed=False), dict(failure_revision=2),
                        dict(partial=dict(remaining=["other"])), dict(trace=None)):
            flow.rounds = [dict(repair, **options)]
            self.assertFalse(flow._standalone_advice(""))
        flow.rounds = [repair]
        flow.source_lines.pop(SITE)
        self.assertFalse(flow._standalone_advice(""))

    def test_confirmed_dispatch_keeps_original_check(self):
        for flag in (True, False):
            hint = ready(caller_fallback=flag).guidance(BUDGET, 0)
            self.assertIn("追踪后续用途", hint)
            self.assertEqual("已核实上层入口" in hint, flag)


SOURCE = """    def _accept(self, item):
        if item.kind:
            return True

    def __iter__(self):
        return iter(self.parts)

    def marker(self):
        pass"""
INSERT = """    def covers(self, right):
        if self.small:
            return combine(right._accept(x) for x in self)

"""
OLD = "    def marker(self):"


def proposed(code=INSERT, tool="replace_text"):
    args = dict(old=OLD) if tool == "replace_text" else dict(start=8, end=8)
    return Action(tool, dict(path="items.py", new=code+OLD, **args))


def risk(code=INSERT, source=SOURCE, tool="replace_text"):
    return iteration_risk(proposed(code, tool), {"items.py":dict(enumerate(source.splitlines(),1))}, bool)


class IterationReviewTests(unittest.TestCase):
    def test_direct_item_forwarding(self):
        for tool in ("edit_lines", "replace_text"):
            found = risk(tool=tool)
            self.assertEqual((found["site"], found["iterator"], found["attribute"]), (2, 5, "kind"))

    def test_skip_narrowed_or_converted_inputs(self):
        for code in (INSERT.replace("self.small", "isinstance(right, Peer)"),
                     INSERT.replace("right):", "right: Peer):"),
                     INSERT.replace("_accept(x)", "_accept(convert(x))"),
                     INSERT.replace("_accept(x)", "accept(x)"),
                     INSERT.replace("in self", "in self if valid(x)"),
                     INSERT.replace("in self", "in other")):
            self.assertIsNone(risk(code))

    def test_no_invented_or_ambiguous_evidence(self):
        for source in (SOURCE.replace("item.kind", "check(item)"), SOURCE.replace("__iter__", "walk"),
                       SOURCE.replace(OLD, "class Elsewhere:\n"+OLD), SOURCE+"\n"+SOURCE,
                       SOURCE.replace(OLD,"    def different(self):")):
            self.assertIsNone(risk(source=source))

    def test_one_challenge_allows_resubmission(self):
        flow = unpaired()
        observe(flow, 8, "items.py", lines(1, SOURCE))
        hint = flow.reject(proposed(), [], 6, BUDGET, 0)
        self.assertIn("复核迭代元素协议", hint)
        self.assertEqual(flow.revision, 0)
        self.assertIsNone(flow.reject(proposed(), [], 6, BUDGET, 0))
        self.assertEqual(flow.phase, "edit")
        self.assertEqual(len(flow.blocked_edits), 1)

    def test_scope_and_reserves(self):
        for mode in ("disabled", "room", "recovery", "permission", "after"):
            flow = unpaired(iteration_review=mode!="disabled")
            observe(flow, 8, "items.py", lines(1, SOURCE))
            if mode == "recovery":
                flow.recovery_step = flow.steps_used
            elif mode == "permission":
                flow.is_editable_path = lambda p:p != "items.py"
            elif mode == "after":
                flow.revision = 1
            self.assertIsNone(flow._iteration_check(proposed(), BUDGET, 470000 if mode=="room" else 0))


LOOKUP = """    try:
        item = self.cache[key].copy()
    except KeyError:
        message = 'unknown page %s'
        log.warning(message, key)"""


def paired(**flags):
    flow = workflow(features=flags)
    run_test(flow, 1, failure(WARNING))
    observe(flow, 2, "front.py", lines(10, "log.warning('unknown page %s', ref)"))
    observe(flow, 3, "view.py", lines(80, LOOKUP))
    flow.steps_used, flow.focused = 4, True
    return flow


def warning_repair():
    flow = paired()
    flow.guidance(BUDGET, 0)
    flow.phase = "edit"
    flow.observe(Action("edit_lines"), dict(ok=True, source_changes=["front.py"]), 4, BUDGET)
    flow.phase = "verify"
    run_test(flow, 5, failure(WARNING))
    return flow


class PairedWarningTests(unittest.TestCase):
    def test_context_is_observed_not_guessed(self):
        for code in (LOOKUP.replace("KeyError","ValueError"), LOOKUP.replace("[key]", ".get(key)"),
                     LOOKUP.replace("    except", "        aux = index[k].copy()\n    except")):
            self.assertIsNone(lookup_context(dict(enumerate(code.splitlines(),1)), len(code.splitlines())-1))
        self.assertEqual(lookup_context(dict(enumerate(LOOKUP.splitlines(),1)),4)["lookup"], "self.cache")

    def test_both_locations_are_required(self):
        flow = paired()
        hint = flow.guidance(BUDGET, 0)
        for word in ("front.py", "view.py", "self.cache[key]"):
            self.assertIn(word,hint)
        for mode in ("disabled", "same", "unknown", "permission"):
            flow = paired(paired_warning=mode!="disabled")
            if mode == "same":
                flow.source_lines.pop("front.py")
            elif mode == "unknown":
                flow.source_lines["view.py"].pop(81)
            elif mode == "permission":
                flow.is_readable_file = lambda p:p != "front.py"
            self.assertNotIn("区分同文警告",flow.guidance(BUDGET, 0))

    def test_refresh_includes_lookup_and_consumes_one_source_slot(self):
        flow = warning_repair()
        action = flow.before_step(6,BUDGET,0)
        self.assertEqual(action.args, dict(path="view.py",start=49,end=98))
        flow.observe(action, dict(ok=True,result=dict(path="view.py",lines=lines(80,LOOKUP))),6,BUDGET)
        self.assertIn("区分同文警告", flow.guidance(BUDGET, 0))
        self.assertEqual(flow.repair_inspections["source"], 1)
        self.assertIsNone(flow.before_step(7,BUDGET,0))

    def test_changed_or_failed_read_does_not_authorize_hint(self):
        for observation in (dict(ok=False), dict(ok=True,result=dict(path="view.py",lines=lines(81,"pass"))),
                            dict(ok=True,result=dict(path="elsewhere.py",lines=lines(80,LOOKUP))),
                            dict(ok=True,result=dict(path="view.py",lines=lines(83,"pass")))):
            flow = warning_repair()
            flow.observe(flow.before_step(6,BUDGET,0),observation,6,BUDGET)
            self.assertNotIn("区分同文警告", flow.guidance(BUDGET,0))


CALL = "send(prepared)"
TYPE = "TypeError: mixed input types"


def external(line=25, error=TYPE, **opts):
    text = ("=== FAILURES ===\n___ test_render ___\ntests/test_output.py:4: in test_render\n"
            f"    assert convert(x)\ncore.py:{line}: in convert\n    {CALL}\n"
            f"C:\\library\\parser.py:33: in send\n    raise TypeError()\nE   {error}\n=== summary ===")
    return failure(error, stdout=text, **opts)


def again(data=None, budget=BUDGET, **flags):
    flow = workflow(features=flags)
    flow.phase = "edit"
    changed(flow, 1)
    flow.phase = "verify"
    run_test(flow, 2, external())
    changed(flow, 3)
    run_test(flow, 4, data or external(27), budget)
    return flow


class ExternalCallTests(unittest.TestCase):
    def test_windows_and_posix_suffix_are_never_read(self):
        for lib in ("C:\\library", "/opt/library"):
            data = external()
            data["stdout"] = data["stdout"].replace("C:\\library",lib)
            seen = []
            site = type_boundary(data,TEST.args,{"core.py"},lambda p:seen.append(p) or True)
            self.assertEqual(seen, ["core.py"])
            self.assertEqual((site["function"],site["line"]), ("convert",25))

    def test_incomplete_or_unconfirmed_never_retry(self):
        for opts in (dict(truncated=True), dict(case_set_sha256="changed"), dict(timeout_seconds=10),
                     dict(command=[]), dict(command=["pytest","--junitxml=x","other.py"])):
            self.assertEqual(len(again(external(**opts)).rounds), 1)
        data = external()
        data["failure_cases"][0]["clipped"] = True
        self.assertEqual(len(again(data).rounds), 1)

    def test_no_mixed_or_unrelated_frames(self):
        for old,new in (("core.py","../core.py"), ("test_render ___","test_other ___"),
                        (CALL,"different(x)"), ("in convert","in other"),
                        ("C:\\library\\parser.py","parser.py"), ("E   TypeError","E   ValueError"),
                        ("    raise", "other.py:1: in f\n    raise")):
            data = external()
            data["stdout"] = data["stdout"].replace(old,new)
            self.assertEqual(len(again(data).rounds),1)
        self.assertEqual(len(again(external(error="TypeError: other")).rounds),1)

    def test_only_for_accessible_modified_file(self):
        for changed_paths,allowed in ((set(),bool),({"core.py"},lambda _:False)):
            self.assertIsNone(type_boundary(external(), TEST.args, changed_paths, allowed))
        self.assertEqual(len(again(type_repair=False).rounds),1)

    def test_shifted_line_reread_and_exact_retest(self):
        flow = again()
        self.assertEqual(flow.rounds[-1]["reason"],"repeat_type_error")
        read = flow.before_step(5,BUDGET,0)
        self.assertEqual(read.args,dict(path="core.py",start=1,end=37))
        flow.observe(read, dict(ok=True,result=dict(path="core.py",lines=lines(27,CALL))),5,BUDGET)
        self.assertIsNone(flow.before_step(6,BUDGET,0))
        self.assertIn("core.py:27",flow.guidance(BUDGET,0))
        changed(flow,6)
        self.assertEqual(flow.before_step(7,BUDGET,0).args, TEST.args)
        run_test(flow,7,external(28))
        self.assertEqual(len(flow.rounds),2)

    def test_stale_source_or_insufficient_funds(self):
        for budget in (replace(BUDGET,remaining_steps=2),replace(BUDGET,remaining_seconds=100)):
            self.assertEqual(len(again(budget=budget).rounds),1)
        flow = again()
        def depleted(_):
            raise PolicyBudgetExceeded("reserved")
        flow.check_reserve = depleted
        self.assertIsNone(flow.before_step(5,BUDGET,0))
        for path,body in (("other.py",CALL),("core.py","pass")):
            flow = again()
            flow.observe(flow.before_step(5,BUDGET,0),dict(ok=True,result=dict(path=path,lines=lines(27,body))),5,BUDGET)
            self.assertTrue(flow.stop_reason)
