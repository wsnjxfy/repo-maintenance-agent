"""Opt-in phase control for the repository maintenance workflow."""

from pathlib import PurePosixPath
import re
import time

from contracts.public_cases import changed_exception, exception_trace, lost_warning, warning_assertion
from .repair import (adds_missing_method, changed_receiver, consumer_review, current_dispatch,
                     dispatch_lead, dispatch_query, frame_read, masking_edit, mixed_dispatch_check,
                     paired_rules, progress, repeated_residual, residual, return_branches, unresolved_rule)
from .challenge import EditContext, failed_files, failure_brief, signature_hint
from .diagnostics import SourceMemory, parameter_group, public_evidence, restored, signature
from .qualified import confirmed_call, qualified_change, warning_call
from .boundaries import caller_excerpt, iteration_risk, lookup_context, type_boundary
from .consumer import (consumer_chain, current_caller_chain, local_guard, probe_methods, refreshed_caller,
                       repeated_use, uncovered_conversion)
from .agent import Action, PolicyBudgetExceeded, WorkflowBudgetReserved
from .indexing import index_method, method_read, method_search, text_class_search
from .evidence import adjacent_rules, excerpts, unused_helpers
from .revision import DispatchRevision
from .return_flow import registry_risk, returned_value


EDIT_TOOLS = {"apply_patch", "replace_text", "create_file", "edit_lines", "revert_file"}
REPAIR_REVIEWS = {"repair_names", "repair_syntax", "linked_repair"}
LOCATE_TOOLS = {"list_files", "search_text", "search_regex", "map_repository", "find_symbol", "read_lines"}
LOCATE_ACTIONS = 12
LOCATE_TOKENS = 100_000
FOCUSED_READS = 2
EDIT_BATCH = 3
VERIFY_ACTIONS = 6
VERIFY_STEPS = 6
VERIFY_TOKENS = 60_000
MAX_FALLBACK_TARGETS = 3
GENERIC_TEST_DIRS = {"tests", "test", "testing"}
TEST_PATH_PATTERN = r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*"
RELATIVE_TEST_PATH = re.compile(TEST_PATH_PATTERN)
TEST_FILE_PATTERN = TEST_PATH_PATTERN + r"\.py"
PUBLIC_TEST_FILE = re.compile(TEST_FILE_PATTERN)
PUBLIC_TEST_NODE = re.compile(
    TEST_FILE_PATTERN + r"(?:::[A-Za-z_]\w*)*::test_?\w*(?:\[[A-Za-z0-9_. /:-]+\])?"
)
SEARCH_TOOLS = {"search_text", "search_regex", "find_symbol"}
REPAIR_TEST_TOOLS = {"read_lines", "search_text", "search_regex", "find_symbol"}
REPAIR_INSPECTION_LIMITS = {"test": 2, "source": 1, "diff": 1}
ARG_TYPES = {"str": (str,), "identifier": (str,), "int": (int,), "bool": (bool,),
             "float": (float, int), "list[str]": (list,)}
REQUIRED_ARGS = {"read_lines": ("path",), "search_text": ("query",), "search_regex": ("pattern",),
                 "find_symbol": ("symbol",), "create_file": ("path",), "run_visible_tests": ("paths",),
                 "map_repository": (), "list_files": (), "show_diff": ()}


def invalid_arguments(tool, args, schema):
    invalid = [key for key in REQUIRED_ARGS.get(tool, schema) if key not in args]
    for key, value in args.items():
        kind = schema.get(key)
        if (type(value) not in ARG_TYPES.get(kind, ()) or
                (kind == "list[str]" and not all(isinstance(item, str) for item in value)) or
                (kind == "identifier" and not value.isidentifier())):
            invalid.append(key)
    if tool == "read_lines" and not invalid:
        start = args.get("start", 1)
        if not args["path"] or start < 1 or args.get("end", start) < start:
            invalid.append("path/start/end")
    return invalid


def validate_phased_tools(names):
    required = {"read_lines", "run_visible_tests", "finish"}
    enabled = set(names)
    if not required <= enabled or not EDIT_TOOLS & enabled:
        raise ValueError("phased workflow requires read_lines, run_visible_tests, finish and an editing tool")


class PhasedWorkflow:
    def __init__(self, is_editable_path, max_total_tokens, model_timeout, *,
                 is_readable_file, is_readable_path, visible_test_targets=(),
                 prioritize_visible_tests=False, can_show_diff=True, enabled_specs=None, check_reserve=None,
                 baseline_probe=False, behavior_target=None, regression_targets=(), variant_target=None, features=None):
        self.is_editable_path = is_editable_path
        self.is_readable_file = is_readable_file
        self.is_readable_path = is_readable_path
        self.prioritize_visible_tests = prioritize_visible_tests
        self.features = dict(restored_failure=True, refresh_locations=True, static_review=True,
                             phase_tools=True, related_sources=True, timeout_recovery=True,
                             compact_context=True, read_ranges=True, direct_verify=True,
                             behavior_probe=True, candidate_guard=True, connection_recovery=True,
                             adaptive_recovery=True, warning_guard=True, partial_repair=True,
                             blank_recovery=True, compact_evidence=True, trace_reads=True,
                             partial_guard=True, read_budget=True, compact_prompt=True,
                             group_repair=True, consumer_review=True, patch_feedback=True,
                             caller_hint=True, fallback_review=True,
                             repair_evidence=True, dispatch_review=True,
                             return_branches=True, dispatch_guidance=True, decorator_names=True,
                             consumer_chain=True, guard_review=True, example_coverage=True,
                             caller_capture=True, recovery_evidence=True, helper_dispatch=True,
                             namespace_advice=True, warning_exception=True, first_edit=True,
                             caller_fallback=True, iteration_review=True, paired_warning=True, type_repair=True,
                             dispatch_delta=True, caller_review=True, method_origin=True, repair_names=True,
                             return_path=True, outer_review=True, registry_review=True, truth_review=True,
                             source_recall=True, observed_rules=True, generated_cases=True,
                             multi_file=True, selector_origin=True, reserve_variants=True,
                             evidence_handoff=True, variant_feedback=True, peer_comparison=True,
                             edit_context=True, counterexample_read=True, variant_checkpoint=True,
                             repair_syntax=True, split_edits=True, linked_repair=True, syntax_checkpoint=True,
                             dispatch_probe=True, early_feedback=True, bare_names=True,
                             challenge_timing=True, iterative_repair=True)
        for key, value in (features or {}).items():
            if key not in self.features or type(value) is not bool:
                raise ValueError(f"Unknown phased feature or non-boolean flag: {key}")
            self.features[key] = value
        self.locate_actions, self.locate_tokens = LOCATE_ACTIONS, LOCATE_TOKENS
        self.extended = False
        self.iterative = False
        self.round_limit = 2
        self.checkpoint_history = []
        self.timing = {}
        self.runtime_review = None
        self.read_limit, self.edit_limit = FOCUSED_READS, EDIT_BATCH
        self.expanded_at = None
        self.searches = 0
        self.recalled = {}
        self.unused = {}
        self.baseline_probe = baseline_probe
        self.baseline = None
        self.baseline_warning = None
        self.warning_pair = None
        self.iteration_review = None
        self.baseline_failures = None
        self.baseline_group = None
        self.consumer = None
        self.consumer_checks = {}
        self.source_totals = {}
        self.qualified_calls = {}
        self._offered_call = None
        self._chain_read = None
        self._offered_checks = {}
        self._interrupted_checks = {}
        self._probe_methods = None
        self._guard_proposal = None
        self.dispatch_checks = []
        self._dispatch_revision = None
        self.dispatch_history = []
        self._returned = None
        self.return_check = None
        self.registry_check = None
        self.review_kind = None
        self._repair_roots = []
        self._index = self._lookup = self._index_hit = None
        self.index_trace = {}
        self.challenged_method = None
        self.blocked_edits = []
        self.review_issues = {}
        self.review_attempt = None
        self.review_deferred = False
        self.pending_test = None
        self.test_history = []
        self.max_total_tokens = max_total_tokens
        self.model_timeout = model_timeout
        self.can_show_diff = can_show_diff
        self.visible_test_targets = tuple(dict.fromkeys(
            target for target in visible_test_targets
            if isinstance(target, str) and PUBLIC_TEST_NODE.fullmatch(target)))
        self.behavior_target = behavior_target if self.features["behavior_probe"] else None
        self.regression_targets = tuple(regression_targets) if self.behavior_target else ()
        if self.behavior_target and (self.visible_test_targets != (self.behavior_target,)
                or not prioritize_visible_tests or not baseline_probe
                or len(self.regression_targets) > MAX_FALLBACK_TARGETS
                or any(not (PUBLIC_TEST_FILE.fullmatch(t) or PUBLIC_TEST_NODE.fullmatch(t))
                       for t in self.regression_targets)):
            raise ValueError("Invalid public behavior protocol")
        self.probe = dict(target=self.behavior_target, baseline=None, reproduced=False,
                          fixed=False, regression="not_run") if self.behavior_target else None
        self.variant_target = variant_target if self.features["generated_cases"] and self.probe else None
        if self.variant_target:
            file = self.variant_target.partition("::")[0]
            if (not PUBLIC_TEST_NODE.fullmatch(self.variant_target) or not self.regression_targets
                    or self.variant_target in (self.behavior_target, *self.regression_targets)
                    or not is_readable_file(file) or is_editable_path(file)):
                raise ValueError("Invalid generated public target")
        self.variants = []
        self.edit_context = EditContext()
        self.pending_files = set()
        self.split_history = []
        self.signature_hint = ""
        self.variant_brief = ""
        self.variant_read_step = None
        self.checkpoint_test = None
        self.reserve_variants = bool(self.variant_target and self.features["reserve_variants"])
        self.handoff = bool(self.variant_target and self.features["evidence_handoff"])
        self.variant_limit = 3 if self.features["variant_feedback"] else 2
        self.write_due = False
        self.reserve_step = None
        self._requested_span = None
        self.correcting = False
        self.phase = "locate"
        self.transitions = []
        self.candidates = set()
        self.read_sources = set()
        self.edited_sources = set()
        self.focused = False
        self.focused_reads = 0
        self.location_actions = 0
        self.revision = 0
        self.edits = 0
        self.repair_inspections = dict.fromkeys(REPAIR_INSPECTION_LIMITS, 0)
        self.precheck_step = None
        self.precheck_outcome = None
        self.first_edit_step = None
        self.first_test_step = None
        self.prioritized_test_step = None
        self.failed_test_cases = ()
        self.first_test_outcome = None
        self.first_test_paths = []
        self.repair_step = None
        self.retest_step = None
        self.verification_status = "not_run"
        self.test_args = None
        self.target_correction = None
        self.stop_reason = None
        self.steps_used = 0
        self.last_request_estimate = 0
        self.memory = SourceMemory()
        self.source_lines = self.memory.current
        self.rounds = []
        self.decisions = []
        self.parameter_errors = 0
        self.pending_read = None
        self.started_repair = None
        self.enabled_specs = enabled_specs or {}
        self.check_reserve = check_reserve
        self.window = None
        self.recovery_step = None
        self.request_failures = []

    def _expand(self, step):
        if not self.features["multi_file"] or self.expanded_at is not None:
            return
        if len(self.read_sources) < 2 and not self._index and not (
                self.consumer and self.consumer.get("pair")):
            return
        self.expanded_at = step
        self.locate_actions, self.locate_tokens = (26, 320_000) if self.extended else (20, 200_000)
        self.read_limit, self.edit_limit = (12, 8) if self.extended else (8, 8)

    def _can_search(self):
        return self.expanded_at is not None and self.searches < (6 if self.extended else 3)

    def _recovery_room(self, budget):
        steps, actions = budget.remaining_steps, budget.remaining_actions
        if self.phase in {"locate", "edit"}:
            return (steps > VERIFY_STEPS and actions > VERIFY_ACTIONS and
                    budget.remaining_seconds >= self.model_timeout + self._time_reserve(budget))
        if self.phase == "review":
            return min(steps, actions) >= 3 and budget.remaining_seconds >= self._time_reserve(budget)
        if self.phase in {"repair", "verify"}:
            timeout = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
            return min(steps, actions) >= 2 and budget.remaining_seconds >= timeout + self.model_timeout
        return False

    def request_failed(self, decision, attempt, error, budget):
        """Only a classified transport failure on this decision can schedule recovery."""
        step = decision["step"]
        sent = attempt.get("step") == step
        if step == self.recovery_step:
            self.request_failures[-1]["outcome"] = "failed" if sent else "withheld"
        cause = attempt.get("failure_kind")
        connection = cause in {"connection", "transient"} and self.features["connection_recovery"]
        blank = (cause == "blank" and self.features["blank_recovery"]
                 and attempt.get("consecutive_blanks", 0) >= 2)
        if sent and (attempt.get("timed_out") or connection or blank):
            reason = "blank" if blank else "connection" if connection else "timeout"
            decision.update(category="request_" + reason, error=str(error))
            return self.recover_request(step, budget, attempt, reason)
        if step == self.recovery_step and isinstance(error, (PolicyBudgetExceeded, RuntimeError, OSError)):
            decision.update(category="recovery_failed", error=str(error))
            return self.verify_after_failure(budget)
        return False

    def recover_request(self, step, budget, attempt, reason):
        """All eligible failures share one new decision for the entire run."""
        event = dict(step=step, phase=self.phase, attempt=attempt["attempt"],
                     reason=reason, kind=attempt["kind"], reserved_tokens=attempt.get("reserved_tokens", 0))
        self.request_failures.append(event)
        if not self.features[reason + "_recovery"]:
            event["outcome"] = "disabled"
            return False
        if self.recovery_step is not None:
            event["outcome"] = "already_used"
        elif not self._recovery_room(budget):
            event["outcome"] = "insufficient_room"
        else:
            self.recovery_step = step + 1
            if self.features["recovery_evidence"] and self.steps_used == step:
                self._interrupted_checks = {k: v for k, v in self._offered_checks.items()
                                            if k in {"chain", "example"}}
                if self._interrupted_checks:
                    event["interrupted_checks"] = sorted(self._interrupted_checks)
            event.update(outcome="scheduled", recovery_step=self.recovery_step)
            if (self.phase == "locate" and self.candidates and not self.focused
                    and self.expanded_at is None):
                self._focus(reason + "_with_candidates")
            return True
        return self.verify_after_failure(budget)

    def verify_after_failure(self, budget):
        """No new model choice or replay of an already tested revision."""
        if self.correcting and self.phase == "edit":
            self.correcting = False
            self._transition("regression", "variant_request_failed")
            self.request_failures[-1]["fallback"] = "regression"
            return True
        if (self.phase == "review" and self.review_kind in REPAIR_REVIEWS
                and min(budget.remaining_steps, budget.remaining_actions) >= 1
                and budget.remaining_seconds >= self.test_args["timeout_seconds"]):
            self.review_deferred = True
            self._transition("retest", "review_request_failed")
            self.request_failures[-1]["fallback"] = "retest"
            return True
        priority = self._prioritized_targets()
        confirmed = (self.test_args and self.test_history and self.test_history[-1]["confirmed"]
                     and self.test_history[-1]["revision"] == 0)
        if not priority and not confirmed:
            return False
        timeout = budget.test_timeout if priority else self.test_args["timeout_seconds"]
        if (not self.revision or self.phase not in {"edit", "review", "verify"}
                or self.first_test_step is not None
                or min(budget.remaining_steps, budget.remaining_actions) < 1
                or budget.remaining_seconds < timeout):
            return False
        if self.review_issues:
            self.review_deferred = True
        self._transition("verify", self.request_failures[-1]["reason"] + "_verify")
        self.request_failures[-1]["fallback"] = "verify"
        return True

    def _current_dispatch_risk(self):
        state = self._dispatch_revision
        if (state and self._location_allowed(state.evidence["path"])
                and current_caller_chain(self.consumer, self.source_lines, self._location_allowed) == state.chain
                and caller_excerpt(state.chain, self.source_lines[state.chain["path"]])):
            return state
        return None

    def _dispatch_change(self, action, changes, reviews, step):
        if (not self.features["dispatch_delta"] or not self.features["dispatch_review"]
                or not self.features["consumer_chain"] or not self.consumer or not self.consumer.get("unresolved")):
            return
        path = self.consumer["pair"]["path"]
        caller = self.consumer["frame"]["path"]
        if caller not in changes and path not in changes:
            return
        old, self._dispatch_revision = self._dispatch_revision, None
        if old:
            old.evidence["invalidated_step"] = step
        if (self.phase != "edit" or caller in changes or caller in self.edited_sources
                or not self._location_allowed(path) or not self._location_allowed(caller)):
            return
        if old:
            rule = old.rule
            chain = current_caller_chain(self.consumer, self.source_lines, self._location_allowed)
            if chain != old.chain:
                return
        else:
            if path in self.edited_sources:
                return
            rule = current_dispatch(self.consumer, self.source_lines, self._location_allowed)
            chain = consumer_chain(self.consumer, self.source_lines, self._location_allowed)
        if rule and chain:
            self._dispatch_revision = DispatchRevision.observe(
                action, self.consumer, rule, chain, self.source_lines.get(path, {}),
                self.source_totals.get(path), reviews.get(path, {}), step, old)
            if self._dispatch_revision:
                self.dispatch_history.append(self._dispatch_revision.evidence)

    def _current_return(self):
        if self._returned and self._returned.current(self.source_lines, self._location_allowed):
            return self._returned
        return None

    def _observe_return(self, action, changes, reviews, step):
        if not self.features["return_path"] or not self.features["consumer_chain"] or not self.consumer:
            return
        path = self.consumer["frame"]["path"]
        if path not in changes:
            return
        if self._returned:
            self.return_check["invalidated_step"] = step
            self._returned = None
            return
        if self.phase != "edit" or changes != [path] or path in self.edited_sources:
            return
        chain = current_caller_chain(self.consumer, self.source_lines, self._location_allowed)
        if chain:
            self._returned = returned_value(action, self.consumer, chain, self.source_lines[path],
                                            reviews.get(path, {}), step)
            if self._returned:
                self.return_check = self._returned.evidence

    def _transition(self, phase, reason):
        if phase == "verify" and self.phase == "review" and self.review_kind in REPAIR_REVIEWS:
            phase = "retest"
        if (phase == "verify" and self.phase == "edit" and self.features["caller_review"]
                and self.features["static_review"] and not self.review_issues and not self.review_deferred
                and self.review_attempt is None
                and reason in {"test_requested", "edit_batch_limit", "finish_requested", "batch_verify"}
                and self.steps_used != self.recovery_step
                and len(self.test_history) == 1 and {"replace_text", "edit_lines"} & self.enabled_specs.keys()):
            state = self._current_dispatch_risk()
            if state:
                self.review_kind = "caller"
                self.review_issues[state.chain["path"]] = [dict(kind="unresolved_dispatch", line=state.chain["caller"])]
            elif self.features["outer_review"] and self._current_return():
                self.review_kind = "returned"
                hit = self.return_check
                self.review_issues[hit["path"]] = [dict(kind="returned_operand", line=hit["caller_use"])]
        if (phase == "verify" and self.phase == "edit" and self.review_issues and not self.review_deferred and
                self.review_attempt is None and self.features["static_review"] and
                {"replace_text", "edit_lines"} & self.enabled_specs.keys()):
            phase = "review"
        self.transitions.append({"step": self.steps_used, "phase": phase, "reason": reason})
        self.phase = phase

    def _focus(self, reason):
        self.focused = True
        self._transition("locate", reason)
        if not self.candidates:
            self.stop_reason = "定位达到限额，尚无可定向读取的源码位置。"

    def redirect(self, destination):
        """Handle a request withheld by a stage reservation."""
        if self.correcting and self.phase == "edit":
            self.correcting = False
            self._transition("regression", "variant_request_reserve")
        elif self.phase == "review":
            self.review_deferred = True
            self._transition("verify", "review_reserve")
        elif destination == "locate":
            self._focus("location_token_limit")
        elif destination == "verify":
            if self.revision:
                self._transition("verify", "verification_reserve")
            else:
                self.stop_reason = "已到验证预留边界，尚无有效源码修改。"
        elif destination == "repair_budget":
            self.stop_reason = "选择公开测试的请求会占用已预留的修正额度。"
        else:
            self.stop_reason = "剩余时间不足以完成当前请求或同一目标的复测。"

    def _time_reserve(self, budget):
        if self._prioritized_targets():
            return (2 + bool(self.regression_targets)) * budget.test_timeout + self.model_timeout
        timeout = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
        extra = budget.test_timeout if self.visible_test_targets and self.target_correction is None else 0
        return 2 * timeout + self.model_timeout + extra

    def _timed_challenge(self):
        return (self.extended and self.features["challenge_timing"] and self._early_feedback()
                and self._variant_readable())

    def _first_test_reserve(self, budget):
        # Primary + two repair/retest pairs, two variant checks, one variant
        # correction and a regression. Optional inspections can yield this time.
        return 3 * self.model_timeout + 6 * budget.test_timeout

    def _correction_floor(self, budget):
        if self._timed_challenge():
            # One write, then primary, variants and regression. A timeout is
            # an upper bound, not a requirement to spend a full request.
            return 3 * budget.test_timeout + min(30, self.model_timeout)
        return self._time_reserve(budget) + self.model_timeout

    def _timed_window(self, budget):
        """End open-ended exploration after a confirmed dispatch and caller."""
        if not self._timed_challenge():
            return None
        reserve = self._first_test_reserve(budget)
        self.timing.setdefault("verify_reserve_seconds", reserve)
        if self.revision:
            if budget.remaining_seconds <= reserve:
                return "time_verify"
            if self.first_edit_step and "ready_step" in self.timing:
                extra = 2 if self._pending_edits() else 0
                if self.steps_used - self.first_edit_step >= 6 + extra:
                    return "batch_verify"
            return None
        if not self.read_sources:
            return None
        if budget.remaining_seconds <= reserve + 2 * self.model_timeout:
            return "time_write"
        if not self._challenge_review() or not self.consumer.get("caller_read_step"):
            return None
        caller = self.consumer["caller"]
        if (not self._location_allowed(caller["path"])
                or caller["line"] not in self.source_lines.get(caller["path"], {})
                or not current_dispatch(self.consumer, self.source_lines, self._location_allowed)):
            return None
        if "ready_step" not in self.timing:
            # Allow further cross-file investigation, without adding another
            # full focused-search allowance after the ordinary locate phase.
            self.timing.update(ready_step=self.steps_used,
                               ready_actions=self.location_actions,
                               write_at=max(16, min(24, self.location_actions + 12)))
        if self.location_actions >= self.timing["write_at"]:
            return "evidence_write"
        return None

    def guard_request(self, budget, used, estimate):
        """Use the adapter's estimate, including its current retry output cap."""
        self.last_request_estimate = estimate
        if self.steps_used == self.recovery_step:
            if not self._recovery_room(budget):
                raise PolicyBudgetExceeded("No room for recovery and verification")
            reserve = 0 if self.phase == "repair" else max(VERIFY_TOKENS, 2 * estimate)
            if self.max_total_tokens is not None and used + estimate + reserve > self.max_total_tokens:
                raise PolicyBudgetExceeded("Recovery would spend verification tokens")
            if self.check_reserve:
                self.check_reserve(estimate + reserve)
        if self.phase == "review" and (budget.remaining_seconds < self._time_reserve(budget)
                or (self.max_total_tokens is not None and used + 2 * estimate > self.max_total_tokens)):
            raise WorkflowBudgetReserved("review")
        if self.phase == "locate" and not self.focused and used + estimate > self.locate_tokens:
            raise WorkflowBudgetReserved("locate")
        if self.phase in {"locate", "edit"}:
            reserve = max(VERIFY_TOKENS, 2 * estimate)
            if (self.max_total_tokens is not None and
                    used + estimate + reserve > self.max_total_tokens):
                raise WorkflowBudgetReserved("verify")
            if self._timed_challenge() and self.correcting:
                if budget.remaining_seconds < self._correction_floor(budget):
                    raise WorkflowBudgetReserved("verify")
                available = budget.remaining_seconds - 3 * budget.test_timeout
            elif self._timed_challenge() and self.revision:
                available = budget.remaining_seconds - self._first_test_reserve(budget)
                if available < min(30, self.model_timeout):
                    raise WorkflowBudgetReserved("verify")
            elif self._timed_challenge() and self.write_due:
                available = budget.remaining_seconds - self._time_reserve(budget)
                if available < min(30, self.model_timeout):
                    raise WorkflowBudgetReserved("verify")
            else:
                available = budget.remaining_seconds - self._time_reserve(budget)
                if available < self.model_timeout:
                    raise WorkflowBudgetReserved("verify")
        else:
            if (self.phase == "verify" and self.max_total_tokens is not None and
                    used + 2 * estimate > self.max_total_tokens):
                raise WorkflowBudgetReserved("repair_budget")
            test_time = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
            available = budget.remaining_seconds - test_time
            if (self._timed_challenge() and self.phase == "repair"
                    and budget.remaining_seconds >= self._correction_floor(budget)):
                available = budget.remaining_seconds - 3 * budget.test_timeout
            if available <= 0 or (self.phase == "verify" and available < self.model_timeout):
                raise WorkflowBudgetReserved("time")
        return min(available, self.model_timeout)

    def _inspect_consumer(self, step, budget, used):
        review = self.consumer
        if (not review or self.phase != "locate" or self.focused or self.revision
                or self.location_actions >= self.locate_actions or used >= self.locate_tokens
                or min(budget.remaining_actions, budget.remaining_steps) <= VERIFY_ACTIONS + 2
                or budget.remaining_seconds <= self._time_reserve(budget) + self.model_timeout
                or step == self.recovery_step):
            return None
        site = review["frame"]
        if "read_step" not in review and "read_lines" in self.enabled_specs and self._location_allowed(site["path"]):
            review["read_step"] = step
            return Action("read_lines", dict(path=site["path"], start=max(1, site["line"]-20),
                                             end=site["line"]+30), "核对异常调用方")
        query = review.get("query")
        lead = review.get("lead")
        if (lead and not query and "lead_step" not in review and not self.write_due
                and "read_lines" in self.enabled_specs and self._location_allowed(lead["path"])
                and lead["start"] not in self.source_lines.get(lead["path"], {})):
            review["lead_step"] = step
            return Action("read_lines", dict(lead), "确认分派注册")
        if (query and "search_step" not in review and "search_regex" in self.enabled_specs
                and self.is_readable_path(query["path"])):
            review["search_step"] = step
            return Action("search_regex", dict(query), "核对同类分派规则")
        pair = review.get("pair")
        if (pair and "pair_step" not in review and "read_lines" in self.enabled_specs
                and self._location_allowed(pair["path"])
                and (pair["path"] not in self.read_sources or
                     (review.get("lead_confirmed") and pair["path"] == lead["path"]
                      and any(row not in self.source_lines.get(pair["path"], {})
                              for row in review.get("pair_lines", ()))))):
            review["pair_step"] = step
            return Action("read_lines", dict(pair), "核对两种类型的处理方式")
        return None

    def _capture_caller(self, budget, used):
        review = self.consumer
        if (not self.features["caller_capture"] or not self.features["caller_hint"]
                or not self.features["consumer_chain"] or self.phase != "locate"
                or not (self.focused or self.handoff or (self.features["observed_rules"] and review
                                         and review.get("cached_rule_step")))
                or self.revision or not review or not review.get("caller") or "caller_read_step" in review
                or "capture_step" in review or self.steps_used == self.recovery_step
                or "read_lines" not in self.enabled_specs or self.focused_reads >= self.read_limit):
            return None
        path, line = review["caller"]["path"], review["caller"]["line"]
        standalone = self.features["caller_fallback"] and not review.get("pair")
        if (path not in self.candidates or line in self.source_lines.get(path, {})
                or not repeated_use(review, self.source_lines, self._location_allowed,
                                    require_dispatch=not standalone)
                or not self._review_room(budget, used)):
            return None
        if standalone:
            review["standalone_capture"] = True
        review["capture_step"] = self.steps_used
        return Action("read_lines", dict(path=path, start=max(1, line-10), end=line+12),
                      "核对上层是否继续使用未决结果")

    def _challenge_review(self):
        return bool(self.variant_target and self.consumer and self.consumer.get("read_ok")
                    and self.consumer.get("pair") and self.consumer.get("caller"))

    def _pending_edits(self):
        return sorted(p for p in self.pending_files if self.source_lines.get(p) and self._location_allowed(p))

    def _linked_caller(self):
        if not (self.features["linked_repair"] and self._challenge_review()
                and self.consumer.get("unresolved") and self.consumer.get("caller_read_step")
                and self.consumer["caller"]["path"] not in self.edited_sources
                and self._location_allowed(self.consumer["pair"]["path"])):
            return None
        chain = current_caller_chain(self.consumer, self.source_lines, self._location_allowed)
        if chain and caller_excerpt(chain, self.source_lines[chain["path"]]):
            return chain
        return None

    def _repair_review(self, changes, action, bounds):
        """One targeted follow-up to a confirmed public failure, then the original retest."""
        if not (self.test_args and self.rounds[-1]["execution_confirmed"]
                and self.review_attempt is None and not self.review_deferred
                and {"replace_text", "edit_lines"} & self.enabled_specs.keys()):
            return False
        path = changes[0]
        if (self.features["repair_syntax"] and self.features["static_review"]
                and len(changes) == len(self.review_issues) == 1 and self._location_allowed(path)
                and not bounds.get("truncated", True)
                and any(x.get("kind") == "syntax" and type(x.get("line")) is int and x["line"] > 0
                        for x in self.review_issues.get(path, ()))):
            self.review_kind = "repair_syntax"
            self.signature_hint = signature_hint(action)
        elif (not self.review_issues and self.dispatch_checks and self.rounds[-1].get("partial")
              and self.dispatch_checks[-1]["revision"] == self.revision
              and "None" in self.dispatch_checks[-1]["observed_returns"]
              and (chain := self._linked_caller())):
            self.review_kind = "linked_repair"
            self.review_issues[chain["path"]] = [dict(kind="unresolved_dispatch", line=chain["caller"])]
        else:
            return False
        self._transition("review", self.review_kind)
        return True

    def _correction_evidence(self, step, budget):
        """Spend real actions only while there is still room to fix, retest and regress."""
        if not (self.correcting and self.phase == "edit"
                and (self.iterative or self._challenge_review() or self._early_feedback())
                and self._variant_readable() and (self.iterative or len(self.variants) == 1)):
            return None
        left = min(budget.remaining_steps, budget.remaining_actions)
        if ((self.iterative or self._challenge_review()) and self.features["variant_checkpoint"]
                and self.features["candidate_guard"]
                and self.checkpoint_test is None and left >= 8
                and budget.remaining_seconds >= 5 * budget.test_timeout + 2 * self.model_timeout):
            self.checkpoint_test = {"step": step, "revision": self.revision}
            self.checkpoint_history.append(self.checkpoint_test)
            return Action("run_visible_tests", dict(paths=list(self.regression_targets),
                          timeout_seconds=budget.test_timeout), "核对修正前回归")
        if (self.features["counterexample_read"] and not self.variant_read_step and left >= 6
                and "read_lines" in self.enabled_specs and self.focused_reads < self.read_limit
                and budget.remaining_seconds >= 4 * budget.test_timeout + self.model_timeout):
            self.variant_read_step = step
            return Action("read_lines", dict(path=self.variant_target.partition("::")[0], start=1, end=110),
                          "核对公开变体输入和断言")
        if self.iterative and self.variants and self._challenge_review():
            last = self.variants[-1]
            caller = self.consumer["caller"]
            if (last.get("exception") and "outer_read" not in last
                    and left >= 6 and "read_lines" in self.enabled_specs
                    and self.features["caller_capture"] and self._location_allowed(caller["path"])
                    and budget.remaining_seconds >= 4 * budget.test_timeout + self.model_timeout):
                last["outer_read"] = step
                return Action("read_lines", dict(path=caller["path"], start=max(1, caller["line"]-24),
                              end=caller["line"]+45), "核对当前版本的外层调用与后续运算")
        return None

    def _early_feedback(self):
        return bool(self.reserve_variants and self.features["early_feedback"]
                    and (self.iterative or (self.consumer and self.consumer.get("read_ok"))))

    def _write_windows(self):
        # Preserve a correction even if the first primary retest needs repair.
        if self._early_feedback():
            return (24, 20, 16) if self.extended else (18, 16, 13)
        return 16, 13, 10

    def _allocate(self, budget):
        """For challenge tasks, preserve a first write window and two red/green loops."""
        self.write_due = False
        if not self.reserve_variants or self.phase not in {"locate", "edit"}:
            return
        left = min(budget.remaining_steps, budget.remaining_actions)
        first, write, verify = self._write_windows()
        if self.correcting:
            self.write_due = (left <= VERIFY_ACTIONS or
                              (self._timed_challenge() and
                               budget.remaining_seconds < 3 * budget.test_timeout + 2 * self.model_timeout))
            if self.iterative and self.variants:
                last = self.variants[-1]
                if last.get("inspections", 0) >= last.get("inspection_limit", 3):
                    self.write_due = True
                    last.setdefault("write_step", self.steps_used)
            return
        window = self._timed_window(budget)
        if self.iterative and not window and self.read_sources:
            if not self.revision and self.location_actions >= 26:
                window = "bounded_write"
            elif self.revision and self.first_edit_step and self.steps_used - self.first_edit_step >= (
                    8 if self._pending_edits() else 6):
                window = "batch_verify"
        if window:
            self.timing.setdefault(window, dict(step=self.steps_used, left=left,
                                                seconds=round(budget.remaining_seconds, 2)))
        if self.revision and (window or left <= verify - (2 if self._pending_edits() else 0)):
            self._transition("verify", window or "challenge_reserve")
        elif self.read_sources and (window or left <= (write if self.revision else first) or self._pending_edits()):
            self.write_due = True
            if self.reserve_step is None:
                self.reserve_step = self.steps_used
            if self.phase == "locate" and not self.focused:
                self._focus("first_write_reserve")

    def before_step(self, step, budget, used):
        if self.stop_reason:
            return None
        self.steps_used = step
        if step == 1:
            self.extended = bool(self.max_total_tokens and self.max_total_tokens >= 960_000
                                 and min(budget.remaining_actions, budget.remaining_steps) >= 60)
            self.iterative = (self.features["iterative_repair"] and self.extended
                              and min(budget.remaining_actions, budget.remaining_steps) >= 120)
            if self.iterative:
                self.round_limit = 6
                if self.features["variant_feedback"]:
                    self.variant_limit = 8
        if (self.phase == "locate" and not self.revision and self.precheck_step is None
                and self.baseline_probe and (self.behavior_target or self.features["restored_failure"]) and step == 1
                and min(budget.remaining_actions, budget.remaining_steps) > VERIFY_ACTIONS + 2
                and budget.remaining_seconds >= budget.test_timeout + self._time_reserve(budget)):
            targets = self._prioritized_targets()
            if len(targets) == 1:
                return Action("run_visible_tests", dict(paths=list(targets), timeout_seconds=budget.test_timeout),
                              "公开基线")
        self._allocate(budget)
        inspection = None if self.write_due else self._inspect_consumer(step, budget, used)
        if inspection:
            return inspection
        if self.correcting and self.phase == "edit" and (
                min(budget.remaining_actions, budget.remaining_steps) < (4 if self.reserve_variants else VERIFY_ACTIONS + 1)
                or budget.remaining_seconds < self._correction_floor(budget)):
            self.correcting = False
            self._transition("regression", "variant_reserve")
        evidence = self._correction_evidence(step, budget)
        if evidence:
            return evidence
        if self.phase == "variants":
            # Never trade the original regression target for an auxiliary example.
            if (min(budget.remaining_steps, budget.remaining_actions) >= (2 if self.reserve_variants else 3)
                    and budget.remaining_seconds >= 2 * budget.test_timeout
                    and self._variant_readable()):
                return Action("run_visible_tests", dict(paths=[self.variant_target],
                              timeout_seconds=budget.test_timeout), "公开变体")
            self.variants.append(dict(step=step, revision=self.revision, outcome="withheld"))
            self._transition("regression", "variant_reserve")
        if self.phase == "regression":
            if (min(budget.remaining_steps, budget.remaining_actions) < 1
                    or budget.remaining_seconds < budget.test_timeout):
                self.probe["regression"] = "withheld"
                self.verification_status = "incomplete"
                self.stop_reason = "剩余额度不足以执行公开回归测试。"
                return None
            return Action("run_visible_tests", dict(paths=list(self.regression_targets),
                          timeout_seconds=budget.test_timeout), "公开回归")
        if self.pending_read:
            request, self.pending_read = self.pending_read, None
            if not self._repair_can_inspect(budget, used):
                self.stop_reason = "重定位余额不足。"
                return None
            self.rounds[-1].update(read_step=step, read_args=request.args)
            return request
        if self.phase == "done":
            return Action("finish", {"reason": "已执行改后可见测试并记录结果。"}, "提交结果")
        if self.phase == "repair" and min(budget.remaining_steps, budget.remaining_actions) < 2:
            self.stop_reason = "剩余额度不足以完成修正和同一目标复测。"
            return None
        if self.phase == "locate" and not self.focused:
            if self.location_actions >= self.locate_actions or used >= self.locate_tokens:
                self._focus("location_limit")
        caller_read = None if self.write_due else self._capture_caller(budget, used)
        if caller_read:
            return caller_read
        if self._lookup and not self.write_due:
            request, self._lookup = self._lookup, None
            path = request.args["path"]
            if (self.phase == "locate" and (not self.focused or (
                    self.features["selector_origin"] and self.focused_reads < self.read_limit))
                    and self.location_actions < self.locate_actions
                    and not self.revision and self._review_room(budget, used) and used < self.locate_tokens
                    and (self._location_allowed(path) if request.tool == "read_lines" else self.is_readable_path(path))):
                self.index_trace[request.tool] = step
                return request
        if self.phase in {"locate", "edit"} and not self.stop_reason:
            if not (self.correcting and self.reserve_variants) and (
                    budget.remaining_actions <= VERIFY_ACTIONS or budget.remaining_steps <= VERIFY_STEPS or
                    budget.remaining_seconds <= self._time_reserve(budget)):
                self.redirect("verify")
        if self.phase == "review":
            can_review = (min(budget.remaining_actions, budget.remaining_steps) >= 3 and
                          budget.remaining_seconds >= self._time_reserve(budget) and
                          (self.max_total_tokens is None or used + 2*self.last_request_estimate <= self.max_total_tokens))
            if self.review_kind:
                can_review = can_review and all(self._location_allowed(p) for p in self.review_issues)
                if self.review_kind == "caller":
                    can_review = can_review and bool(self._current_dispatch_risk()) and self._review_room(budget, used)
                elif self.review_kind == "returned":
                    can_review = can_review and bool(self._current_return()) and self._review_room(budget, used)
                elif self.review_kind == "linked_repair":
                    can_review = (can_review and bool(self._linked_caller())
                                  and min(budget.remaining_steps, budget.remaining_actions) >= 4)
            if can_review and self.check_reserve:
                try:
                    self.check_reserve(2*self.last_request_estimate)
                except PolicyBudgetExceeded:
                    can_review = False
            if not can_review:
                self.review_deferred = True
                self._transition("verify", "review_reserve")
        if self.phase == "verify" and self.pending_test:
            test, self.pending_test = self.pending_test, None
            if not self._prioritized_targets() and not self.test_args:
                if budget.remaining_actions < 1 or budget.remaining_seconds < budget.test_timeout:
                    self.stop_reason = "检查后剩余额度不足以验证。"
                    return None
                return test
        pending = (self.target_correction if self.phase == "verify" and self.target_correction
                   and self.target_correction["attempt_step"] is None else None)
        prioritized = self._prioritized_targets() if self.phase == "verify" else ()
        test_args = self.test_args
        if pending:
            test_args = {"paths": pending["corrected_paths"], "timeout_seconds": pending["effective_timeout"]}
        elif prioritized:
            test_args = {"paths": prioritized, "timeout_seconds": budget.test_timeout}
        if self.phase in {"verify", "retest"} and test_args and not self.stop_reason:
            if budget.remaining_actions < 1 or budget.remaining_seconds < test_args["timeout_seconds"]:
                self.stop_reason = "剩余动作或时间不足以按原参数执行可见验证。"
                return None
            if pending:
                pending["attempt_step"] = step
            elif prioritized:
                self.prioritized_test_step = step
            args = {"paths": list(test_args["paths"]), "timeout_seconds": test_args["timeout_seconds"]}
            return Action("run_visible_tests", args, "验证")
        return None

    def _dispatch_guidance(self, review, budget, used):
        """Prioritize missing evidence within the existing menu, never require an extra turn."""
        # Surface the evidence when found and at the transition to editing,
        # without repeating it on every ordinary search or read.
        if (self.revision or self.phase not in {"locate", "edit"} or self.steps_used == self.recovery_step
                or not (self.steps_used == review.get("pair_step", -2) + 1 or self.focused or self.phase == "edit")
                or not self._location_allowed(review["frame"]["path"])
                or not self._location_allowed(review["pair"]["path"])):
            return ""
        hint = ""
        caller = review.get("caller")
        if (caller and self.features["caller_hint"] and "read_lines" in self.enabled_specs
                and caller["path"] in self.candidates and self.focused_reads < self.read_limit
                and min(budget.remaining_steps, budget.remaining_actions) > VERIFY_ACTIONS + 2
                and budget.remaining_seconds > self._time_reserve(budget) + self.model_timeout
                and used < self.locate_tokens and "caller_read_step" not in review):
            path, line = caller["path"], caller["line"]
            if line not in self.source_lines.get(path, {}):
                hint = (f"优先补读上层调用点 {path}:{line}（建议 {max(1, line-10)}–{line+12} 行），"
                        f"核对同名 {caller['function']} 如何进入异常分支。")
        rule = review.get("unresolved")
        if rule and self.features["fallback_review"]:
            hint += (f"检查未决分支。{review['pair']['path']}:{rule['line']} 的 {rule['handler']}"
                     f" 在两个 {rule['operand']} 上返回 None。若新增混合分派，核实未决结果是否仍会进入"
                     f"{review['frame']['function']} 的异常调用。用 note 简记源码依据、一个无法判定的输入"
                     "及应保留的行为。不要把未决强制转成真假或吞掉异常。")
        return hint

    def _remaining_exception(self, review):
        if (not self.features["repair_evidence"] or self.phase != "repair" or not self.rounds
                or self.steps_used == self.recovery_step):
            return ""
        receiver = self.rounds[-1].get("remaining_receiver")
        if not receiver:
            return ""
        rule = current_dispatch(review, self.source_lines, self._location_allowed)
        if not rule:
            return ""
        site = review["frame"]
        return (f"复核剩余异常。{site['path']}:{site['line']} 的 {review['statement']} 仍失败，"
                f"接收对象从 {review['receiver']} 变成 {receiver}。"
                f"已读 {review['pair']['path']}:{rule['line']}，{rule['handler']} 对两个"
                f" {rule['operand']} 返回 None。检查 {review['types']} 混合调用的真、假、未决三条路径。"
                "即使确定值能提前返回，未决值是否仍到达该调用？核对调用方的类型前提与库中保留"
                "未决结果的惯例，避免强设真假或吞异常。")

    def _pending_advice(self):
        if self.steps_used == self.recovery_step:
            return None
        if self.phase == "repair" and self.rounds and self.features["return_branches"]:
            check = self.rounds[-1].get("return_check")
            if (check and "guidance_step" not in check and check["revision"] == self.revision
                    and self._location_allowed(check["path"])):
                return check
        if self.phase == "edit" and self.dispatch_checks and self.features["dispatch_guidance"]:
            check = self.dispatch_checks[-1]
            if (check.get("guidance_status") == "unreviewed" and self.consumer
                    and self._location_allowed(check["path"])
                    and self._location_allowed(self.consumer["frame"]["path"])):
                return check
        return None

    def guidance_used(self):
        """Only count an existing decision that actually returned an action."""
        if (self.iterative or self._timed_challenge()) and self.correcting and self.variants:
            last = self.variants[-1]
            if "feedback_step" in last:
                last.setdefault("feedback_action_step", self.steps_used)
        if self._offered_call:
            self._offered_call["guidance_step"] = self.steps_used
            self._offered_call = None
        for key, evidence in self._offered_checks.items():
            self.consumer_checks[key] = dict(evidence, guidance_step=self.steps_used)
        self._offered_checks.clear()
        if self.steps_used == self.recovery_step:
            self._interrupted_checks.clear()
        check = self._pending_advice()
        if check:
            check.update(guidance_step=self.steps_used, guidance_status="presented")

    def _edit_advice(self):
        check = self._pending_advice()
        if not check:
            return ""
        if "exits" in check:
            exits = "、".join(f"{r['line']} 行依赖 {','.join(r['interfaces'])}" for r in check["exits"])
            return (f"核对返回分支。{check['path']} 的 {check['receiver']} 可能切换容器，"
                    f"提前和普通出口分别在 {exits}。逐一核对空与非空结果的类型、形状和索引语义。")
        if "helper" in check:
            helper = check["helper"]
            return (f"复核辅助函数。{check['handler']} 把两个参数转给 {helper['name']}，其中有类型分支"
                    "返回 None。核对外层是否仍传递未决值、等价表示能否走同一路径。"
                    "保留未知与否定的区别，检查上层调用通用运算前的适用条件。")
        returns = "、".join("结构比较" if kind == "comparison" else kind for kind in check["observed_returns"])
        return (f"复核新增分派。{check['path']} 的 {check['handler']} 按具体类型分流，"
                f"可见返回有 {returns}。核对等价表示、交换两侧后的结论是否一致。"
                "结构不等能否证明不等？信息不足时保留未决结果，比较先代入再判断与先判断再代入。")

    @staticmethod
    def _chain_hint(chain):
        return (f"追踪后续用途。{chain['path']} 第 {chain['site']} 行出错的 {chain['variable']} "
                f"在第 {chain['repeated']} 行按相同算式重算，第 {chain['downstream']} 行传给 "
                f"{chain['operation']}。仅保护一次属性访问能覆盖后续运算吗？"
                f"上层第 {chain['caller']} 行调用 super 后，第 {chain['caller_use']} 行还对 "
                f"{chain['result']} 的结果使用同一运算，内层提前返回能覆盖上层吗？"
                "优先检查进入通用算法之前的适用条件，保留已经能判定的结果。"
                "推演含一个未知量时先化简再代入、先代入再化简及普通算术输入，避免吞异常或一律返回原值。")

    def _restore_checks(self, task):
        """Recompute the failed request's compact evidence, never resend its text or action."""
        saved = self._interrupted_checks
        review = self.consumer
        if (not self.features["recovery_evidence"] or not saved or self.revision
                or self.phase not in {"locate", "edit"}
                or not current_dispatch(review, self.source_lines, self._location_allowed)):
            return ""
        hint = ""
        if "chain" in saved and self.features["consumer_chain"]:
            chain = consumer_chain(review, self.source_lines, self._location_allowed)
            if chain and chain == saved["chain"]:
                self._offered_checks["chain"] = chain
                hint += (f"{chain['path']} 的 {chain['downstream']} 和上层 {chain['caller_use']} 行都用 "
                         f"{chain['operation']}。检查上层 {chain['caller']} 行进入通用算法前的类型条件，"
                         "保留可代入的未决结果。")
        if ("example" in saved and self.features["example_coverage"] and self._probe_methods is not None
                and self._available_visible_tests()):
            example = uncovered_conversion(task, review["types"], self._probe_methods)
            if example and example == saved["example"]:
                self._offered_checks["example"] = example
                hint += f"题面 .{example['method']}({example['operand']}) 未在公开复现直接出现，核对转换协议。"
        if hint:
            self._offered_checks["recovery"] = dict(restored=sorted(self._offered_checks))
            return "恢复已核实线索。" + hint
        return ""

    def _standalone_advice(self, task):
        review = self.consumer
        if (not self.features["caller_fallback"] or not self.features["consumer_chain"]
                or not self.features["caller_hint"]
                or not review or review.get("pair") or not review.get("caller_read_step")):
            return ""
        if self.phase == "repair" and self.rounds:
            repair = self.rounds[-1]
            trace = repair.get("trace")
            if (not repair["execution_confirmed"] or repair["failure_revision"] != self.revision
                    or not trace or not trace["frames"] or trace["frames"][-1] != review["frame"]
                    or trace["case"] != review["case"] or trace["kind"] != "AttributeError"
                    or not self.baseline or self.baseline["target"] != self.test_args
                    or (repair.get("partial") or {}).get("remaining") != [review["case"]]):
                return ""
        elif self.revision or not self.focused or self.phase != "locate":
            return ""
        chain = current_caller_chain(review, self.source_lines, self._location_allowed)
        if not chain:
            return ""
        self._offered_checks["standalone"] = chain
        hint = (f"核实上层后续运算。{chain['path']} 第 {chain['caller']} 行调用 super，"
                f"内层第 {chain['downstream']} 和外层第 {chain['caller_use']} 行都调用 {chain['operation']}。"
                "只在内层返回未决对象，外层仍可能把它转为算术表达式。核对先代入再化简与反向顺序。")
        if self.phase == "repair" or "standalone" not in self.consumer_checks:
            hint += caller_excerpt(chain, self.source_lines[chain["path"]])
        if self.features["example_coverage"] and self._probe_methods is not None and self._available_visible_tests():
            example = uncovered_conversion(task, review["types"], self._probe_methods)
            if example:
                hint += f"题面 .{example['method']}({example['operand']}) 未被公开复现直接覆盖，核对已有转换协议。"
        return hint

    def _consumer_advice(self, task):
        self._offered_checks.clear()
        review = self.consumer
        if not review or not review.get("unresolved"):
            return self._standalone_advice(task)
        if self.steps_used == self.recovery_step:
            return self._restore_checks(task)
        if self.phase == "repair" and self.rounds and "guard_written" in self.consumer_checks:
            repair = self.rounds[-1]
            failures = (repair.get("failures") or {}).get("failures", {})
            case = review["case"]
            if ("residual" not in self.consumer_checks and repair["execution_confirmed"]
                    and repair["failure_revision"] == self.revision and self.baseline
                    and self.baseline["target"] == self.test_args
                    and (repair.get("partial") or {}).get("remaining") == [case]
                    and re.match(r"(?:assert |AssertionError:)", failures.get(case, ""))
                    and self._location_allowed(review["frame"]["path"])
                    and self._location_allowed(review["pair"]["path"])):
                self._offered_checks["residual"] = dict(failure_step=repair["failure_step"])
                return ("复核剩余断言。原异常用例现在是断言失败。先前只给局部调用加了条件，"
                        "后续运算对未决对象是否适用仍未验证。分别推演确定真、确定假和含一个未知量的输入，"
                        "核对上层是否还会把未决结果交给通用算法。仅依据当前可见源码编辑。")
            return ""
        if (self.revision or self.phase not in {"locate", "edit"}
                or not (self.focused or self.phase == "edit")):
            return ""
        hint = ""
        if self.features["consumer_chain"] and "chain" not in self.consumer_checks:
            chain = consumer_chain(review, self.source_lines, self._location_allowed)
            if chain:
                self._offered_checks["chain"] = chain
                hint = self._chain_hint(chain)
                if self.features["caller_fallback"]:
                    hint += caller_excerpt(chain, self.source_lines[chain["path"]])
        if (self.features["example_coverage"] and "example" not in self.consumer_checks
                and self._probe_methods is not None and self._available_visible_tests()
                and current_dispatch(review, self.source_lines, self._location_allowed)):
            example = uncovered_conversion(task, review["types"], self._probe_methods)
            if example:
                self._offered_checks["example"] = example
                hint += (f"核对题面转换。题面还展示 .{example['method']}({example['operand']})，"
                         "已完整读取的公开复现未直接调用该方法。查找已有转换协议，核对哪些输入能安全转换，"
                         "如何与双向比较共用逻辑，避免无限枚举。示例本身不证明预期输出。")
        return hint

    def _first_edit_chain(self):
        if (not self.features["first_edit"] or not self.features["consumer_chain"]
                or not self.focused or self.phase != "locate" or self.revision
                or not self._chain_read or self.steps_used <= self._chain_read
                or not EDIT_TOOLS.intersection(self.enabled_specs)):
            return None
        # A read consumed the original hint. Scope it to the next decision,
        # a related recovery, and at most one decision after that recovery.
        recovery = self.recovery_step
        if self.steps_used != self._chain_read + 1 and not (
                recovery == self._chain_read + 2 and self.steps_used in (recovery, recovery+1)):
            return None
        chain = consumer_chain(self.consumer, self.source_lines, self._location_allowed)
        if chain and dict(chain, guidance_step=self._chain_read) == self.consumer_checks.get("chain"):
            return chain

    def first_edit_cap(self):
        if (self.recovery_step and self.steps_used == self.recovery_step + 1
                and self.focused_reads >= self.read_limit and self.request_failures
                and self.request_failures[-1]["reason"] == "timeout"
                and self.request_failures[-1]["outcome"] == "action_returned"
                and self._first_edit_chain()):
            return 12288
        return None

    def _first_edit_advice(self):
        chain = self._first_edit_chain()
        if not chain:
            return ""
        path = self.consumer["pair"]["path"]
        rule = current_dispatch(self.consumer, self.source_lines, self._location_allowed)
        line = rule["line"]
        anchor = "\n".join(self.source_lines[path][i] for i in range(line-2, line+1))
        self._offered_checks["first_edit"] = dict(read_step=self._chain_read, path=path, line=line)
        return (f"优先完成首处修改。{path} 的现有兜底规则如下，保留其未决语义。\n{anchor}\n"
                f"未决时 {chain['path']} 的 {chain['downstream']} 和上层 {chain['caller_use']} 行"
                f"仍会调用 {chain['operation']}。先选一个证据充分的入口做最小编辑，"
                "兼顾双向输入与代入后仍可化简，别只保护首次访问。避免重复查阅或一次重写整套逻辑。")

    @staticmethod
    def _call_hint(check):
        return (f"核对调用来源。{check['path']} 第 {check['line']} 行新增 "
                f"{check['root']}.{check['attr']}，同文件第 {check['example']} 行使用 "
                f"{check['provider']}.{check['attr']}。确认导入来源与参数是否适用。")

    def _namespace_advice(self):
        self._offered_call = None
        if (not self.features["namespace_advice"] or self.phase not in {"edit", "repair"}
                or self.steps_used == self.recovery_step or len(self.rounds) > 1):
            return ""
        for path, check in self.qualified_calls.items():
            if "guidance_step" not in check and self._location_allowed(path):
                self._offered_call = check
                return self._call_hint(check)
        return ""

    def _warning_advice(self):
        if not self.features["paired_warning"] or not self.baseline_warning or self.steps_used == self.recovery_step:
            return ""
        if self.phase == "locate" and self.focused and not self.revision:
            entries = [("", warning) for warning in self.baseline_warning["warnings"] if warning]
            hits = self.memory.rank(entries, (), self._location_allowed, include_hints=False)
            sites = [h for h in hits if h["emit_line"]]
            if (len(sites) != 2 or sites[0]["path"] == sites[1]["path"]
                    or sites[0]["literal"] != sites[1]["literal"]):
                return ""
            observed = [(site, lookup_context(self.source_lines[site["path"]], site["line"])) for site in sites]
            if sum(bool(context) for _, context in observed) != 1:
                return ""
            site, context = next((h, c) for h,c in observed if c)
            producer = next(h["path"] for h in sites if h != site)
            self.warning_pair = dict(context, path=site["path"], warning_line=site["line"], producer=producer)
        elif self.phase == "repair" and self.rounds and self.rounds[-1].get("paired_lookup"):
            if not self.rounds[-1].get("lookup_confirmed"):
                return ""
        else:
            return ""
        pair = self.warning_pair
        if not pair or not self._location_allowed(pair["path"]) or not self._location_allowed(pair["producer"]):
            return ""
        context = lookup_context(self.source_lines.get(pair["path"], {}), pair["warning_line"])
        if not context or any(pair[k] != value for k, value in context.items()):
            return ""
        return (f"区分同文警告。{pair['producer']} 和 {pair['path']} 均能发出该警告。"
                f"后者第 {pair['line']} 行查 {pair['lookup']}[{pair['key']}]，第 {pair['handler']} 行捕获缺键。"
                "核对解析和消费两端。解析时保留原始标识、显式标题和缺省值，"
                "特殊目标优先沿用消费端相邻分支的构造方式，避免伪造共享表项，保留真正缺失时的诊断。")

    def _peer_advice(self):
        review = self.consumer or {}
        path = (review.get("pair") or {}).get("path")
        if not (self.features["peer_comparison"] and path and self._location_allowed(path)):
            return ""
        rules = adjacent_rules(self.source_lines.get(path, {}), review.get("types", ()),
                               review.get("handlers", ()))
        if not rules:
            return ""
        return (f"{path} 还读到了同一函数的其他组合（行号、类型）{rules}。"
                "把同一对象换成等价表示后，分别与第三类对象比较，两种参数顺序的结论应一致。"
                "检查可证的有限与无限、空与非空冲突。不能证明时保留未知，勿对整类无条件判假。")

    def _cross_file_advice(self):
        if self.phase not in {"locate", "edit", "repair", "review"}:
            return ""
        hints = []
        if self.iterative and self.phase in {"locate", "edit"} and not self.correcting:
            hints.append("区分题面复现与相邻回归。若修改共享函数，检查每个调用方的输入和返回类型，"
                         "优先在语义发生差异的边界处理。涉及路径时同时核对文件、目录和相邻同前缀路径，"
                         "避免改变无关入口的默认行为。")
        if self.expanded_at is not None and self.phase in {"locate", "edit"} and not self.write_due:
            hints.append(f"多文件上限为定位 {self.locate_actions} 个动作、补读 {self.read_limit} 次、"
                         f"连续编辑 {self.edit_limit} 次。保留验证时间，完成即验证。")
        if self.variant_target and self.phase in {"locate", "edit"}:
            hints.append("原复现通过后自动执行派生的公开变体，验证相反输入和操作顺序。")
        if self.handoff:
            if self._requested_span and self._requested_span[0] + 1 == self.steps_used:
                _, path, first, last = self._requested_span
                text = self._cached_excerpt(path, first, last)
                if text:
                    hints.append(f"按请求重显已读源码（数据）{path}\n{text}\n")
            if self.consumer and self.consumer.get("read_ok"):
                hints.append(self._peer_advice())
                hints.append("逐项核对公开契约：正反子集、直接构造相等关系、化简、表示转换。"
                             "换一种有限表示和参数顺序。用可判定的形状、基数上下界或成员反例先排除不相等，"
                             "符号可能重合，结构差异不能直接判假。不可枚举时避免展开。"
                             "对未知结果检查外层进入父类之前及返回后的运算，保留代入后再求值的能力。")
            if self.index_trace.get("confirmed"):
                hints.append("输出容器变化不应跳过原变换的校验、空选择警告或子类行为。"
                             "对照零列和非空输出，原变换只执行一次，保留真正变换后的值。")
        if self.reserve_variants and self.phase == "edit" and self.revision and not self.correcting:
            hints.append(f"移交验证请用 run_visible_tests，参数 paths 为 {[self.behavior_target]}。")
        if self._challenge_review() and self.features["edit_context"]:
            if self.phase in {"locate", "edit"} and not self.correcting:
                hints.append("在两个输入类型中分别找正向与反向实现。先写能区分真、假、未知的分派。"
                             "代入前不可用结构不等作反证。只在内层检查属性可能让非数值进入后续线性化，"
                             "核对最外层调用父类前后的全部运算。")
            if self.correcting or self.phase == "review" or self.edits:
                hints.append(self.edit_context.guidance(self.consumer, self._location_allowed, self.steps_used))
        if self.phase in {"locate", "edit", "repair"} and not self.correcting:
            pending = self._pending_edits()
            if pending:
                hints.append(f"跨文件补丁未应用，仍未见后续写入的文件 {pending}。"
                             "每次用 replace_text 替换一个文件的唯一片段，保留原签名，不要重发整份补丁。")
            if (self.write_due or self.phase == "repair" or pending) and (chain := self._linked_caller()):
                pair = self.consumer["pair"]["path"]
                if pair not in self.edited_sources:
                    line = self.consumer["unresolved"]["line"]
                    snippet = self._cached_excerpt(pair, max(1, line-3), line)
                    if snippet:
                        hints.append(f"先处理 {pair} 的构造分派。已有兜底原文（数据）\n{snippet}\n"
                                     "插入新规则时保留原兜底，不重抄无关函数。")
                hints.append(f"核对上层 {chain['path']}:{chain['caller']}。未知结果会再次进入 "
                             f"{chain['operation']}。分别确认构造、化简、表示转换已落实，导入本身不改变行为。")
        if self.correcting:
            last = self.variants[-1]
            if self.iterative and self._variant_readable():
                left = max(0, last.get("inspection_limit", 3)-last.get("inspections", 0))
                hints.append(f"本轮最多再主动查阅 {0 if self.write_due else left} 次。不要反复查看相同差异。")
                if "delta" in last:
                    hints.append(f"相同公开用例集的通过数变化 {last['delta']:+d}。")
                    if last["delta"] <= 0:
                        hints.append("上一处改动未增加通过数。沿失败输入追踪下一个实际调用点，"
                                     "不要继续扩大原有兜底分支。")
                if last.get("same_case"):
                    hints.append(f"同一反例仍异常，前后类别为 {self.variants[-2]['exception']}、"
                                 f"{last['exception']}。核对未决值离开内层后的首个不适用操作。")
                outer = last.get("outer")
                if outer and last["revision"] == self.revision and self._location_allowed(outer["path"]):
                    snippet = self._cached_excerpt(outer["path"], outer["start"], outer["end"])
                    if snippet:
                        hints.append(f"本轮重新定位的外层函数（数据）{outer['path']}，"
                                     f"第 {outer['call']} 行调用父类，结果 {outer['result']} "
                                     f"在第 {outer['use']} 行继续使用。\n{snippet}\n"
                                     "即便内层提前返回，外层仍可能继续计算。先验证调用前提与后续运算的"
                                     "适用范围，必要时在外层分流。保持未决输入在代入后仍可求值。")
            if self.variant_brief and self._variant_readable():
                last.setdefault("feedback_step", self.steps_used)
                hints.append(f"反例断言及调用位置（数据）{self.variant_brief}。"
                             "区分代入前已判假和未决后抛异常。直接替换原规则，不要用别名重复注册。")
                if self._timed_challenge() and (chain := self._linked_caller()):
                    excerpt = caller_excerpt(chain, self.source_lines[chain["path"]])
                    hints.append(f"已读调用方（数据）{chain['path']}\n{excerpt}\n"
                                 "沿未决返回值追踪到首个不适用的操作，核对进入调用前和返回后的类型约束。")
            if last.get("examples"):
                hints.append(f"上次未过的公开样例（数据）{last['examples']}。")
            hints.append("公开变体失败。对照失败样例与原行为，核对调用链、参数顺序和输入边界。"
                         "一次成功编辑后立即复测，请将依赖与调用一并写全，不要修改检查。")
        for path, names in self.unused.items():
            if self._location_allowed(path):
                hints.append(f"{path} 新增 {names} 未见模块内使用点。检查实际调用和参数传递。")
        if self.features["observed_rules"] and self.consumer:
            caller = self.consumer.get("caller")
            if (caller and self._location_allowed(caller["path"])
                    and caller["path"] not in self.edited_sources
                    and any(not item.get("invalidated_step") for item in self.dispatch_checks)):
                hints.append(f"混合分派的未决返回仍须复核 {caller['path']} 第 {caller['line']} 行。"
                             "检查进入父类前的类型前提、父类返回后继续执行的运算。")
        if (self.features["source_recall"] and self.window is not None and
                (self.phase != "locate" or self.focused or self.steps_used == self.recovery_step
                 or len(self.read_sources) >= 2 or self._index)):
            text, spans = excerpts(self.source_lines, self._location_allowed, self.window,
                                   self.consumer, self.index_trace.get("confirmed"),
                                   limit=2400 if self.steps_used == self.recovery_step else 4200)
            if spans:
                self.recalled[self.steps_used] = spans
                hints.append("已读源码节选（数据，行号含端点）"+text+"\n")
        return "".join(hints)

    def guidance(self, budget, used, *, task=""):
        remaining = f"剩余 {budget.remaining_actions} 个动作、{budget.remaining_steps} 个步骤。"
        if self.phase == "locate" and not self.focused:
            detail = "用题面定位具体源码。读到证据后用 note 记录位置、行为和验证思路，再编辑。"
            if self.precheck_step is None:
                detail += "可选择一次最小公开测试作改前对照。"
            else:
                detail += f"已经执行过改前公开测试，结果为 {self.precheck_outcome}。"
        elif self.phase in {"locate", "edit"}:
            detail = self._focused_next()
        elif self.phase == "review":
            detail = (f"编辑检查发现新增问题 {self.review_issues}。仅可对所列文件做一次定向修改。"
                      "结合已读代码确认绑定关系，修正后立即验证。")
            if any(x["kind"] == "unbound_runtime_name" for issues in self.review_issues.values() for x in issues):
                detail += "检查函数体中裸名称的实际绑定及导入别名，其他函数的局部导入不可见。不要跳过原验证。"
            if self.review_kind == "caller":
                state = self._current_dispatch_risk()
                detail = "证据不足可直接选择 run_visible_tests。"
                if state:
                    chain = state.chain
                    detail += ("上层未决路径复核。新增双向规则仍可能无法判定。" + self._chain_hint(chain)
                               + caller_excerpt(chain, self.source_lines[chain["path"]])
                               + "只允许一次上层文件修改。检查调用父类之前，若输入不支持通用算术，"
                               "能否保留未决关系，避免内外两次进入算术路径？勿吞异常、禁用全部化简或丢失可判定结果。"
                               "核对同一未知量代入两值、另一种有限表示、转换和普通算术。")
            elif self.review_kind == "paired":
                detail = (f"反例涉及两个位置，已写入一处。可再修改一次 {list(self.review_issues)}，"
                          "检查另一处仍存在的提前判假或未决落入算术风险。也可用 run_visible_tests 直接复测。")
            elif self.review_kind == "returned":
                detail = "仅可在核实的上层文件定向修改一次，证据不足可选择 run_visible_tests。"
                state = self._current_return()
                if state:
                    detail += state.advice()
            elif self.review_kind == "repair_syntax":
                detail += ("编译失败会使整个模块无法导入。只修正所报语法，优先使用唯一的短片段 replace_text，"
                           "保留未改函数的原签名。" + self.signature_hint)
            elif self.review_kind == "linked_repair":
                chain = self._linked_caller()
                detail = "证据不足可用 run_visible_tests 按原参数复测。"
                if chain:
                    detail += ("刚补充分派，但未知输入仍可能触发原异常。仅允许一次上层文件修改。"
                               "检查调用父类前能否按类型分流，保留未决结果和正常运算。"
                               + caller_excerpt(chain, self.source_lines[chain["path"]]))
            elif self.review_kind == "repair_names":
                detail += (f"复核修正中的作用域。新增片段的属性根包括 {self._repair_roots}。"
                           "逐一检查当前函数可见的绑定，其他函数内的局部导入在这里不可用。"
                           "保留可选依赖的加载条件。证据不足可直接选择 run_visible_tests 复测原目标。")
        elif self.phase == "verify":
            detail = "下一动作选择 run_visible_tests，指定现有公开测试目标。"
            if self.visible_test_targets:
                targets = "、".join(self.visible_test_targets[:MAX_FALLBACK_TARGETS])
                detail += f"优先使用任务已配置的小目标：{targets}。"
        else:
            detail = self._repair_next(budget, used)
        if self.probe and self.precheck_step:
            detail += (f"题面复现 {self.behavior_target} 改前为 {self.precheck_outcome}。"
                       "逐项核对题面操作、输出及不应变化的行为。控制器安排同目标复测。")
        if self.phase in {"locate", "edit", "repair"}:
            group = self.baseline_group
            if group and group["kind"] == "assertion":
                params = [name.partition("[")[2][:-1] for name in group["failed"]]
                detail += f"多组输入出现相同断言，追踪共同入口和分支。参数示例 {params[:4]}。"
                if all(p.endswith(("/", "\\")) for p in params):
                    detail += ("检查相对前缀、规范化与末尾分隔符是否改变匹配语义。分别跟踪目录遍历、"
                               "子树剪枝和叶子筛选，保留原始输出路径，兼顾相似前缀和正常输入。")
            review = self.consumer
            retained = self._remaining_exception(review)
            if retained:
                detail += retained
            elif review and review["read_ok"]:
                site = review["frame"]
                check = self.features["repair_evidence"]
                if not check or (self._location_allowed(site["path"]) and site["path"] not in self.edited_sources):
                    detail += (f"改前 {review['case']} 在 {site['path']}:{site['line']} 调用 {review['statement']}，"
                               f"{review['receiver']} 缺少 {review['attribute']}。先检查为何该类型进入通用算法，"
                               "分开处理断言与异常。优先核对构造、类型分派、正反操作和不适用时的回退。"
                               "避免给所有对象新增方法、把未知当成否定或无界枚举。"
                               "逐项核对题面中复现脚本未覆盖的操作，特别是反向调用、转换和无法判定的输入。")
                rules = [r for r in review.get("rules", ()) if not check or (
                    r.rpartition(":")[0] not in self.edited_sources and self._location_allowed(r.rpartition(":")[0]))]
                if rules:
                    detail += f"已定位同类二元规则 {rules}，检查是否遗漏对应类型组合。"
                if review.get("handlers") and (not check or (
                        review["pair"]["path"] not in self.edited_sources
                        and self._location_allowed(review["pair"]["path"]))):
                    detail += (f"已读 {review['pair']['path']} 中的 {review['handlers']}。"
                               f"分别追踪 {review['types']} 的同型和混合调用。用相等输入、只改一侧的反例"
                               "和交换两侧后的结果推演默认分支，区分不等与无法判定。")
                    detail += self._dispatch_guidance(review, budget, used)
        if self.phase in {"locate", "edit"}:
            if self.phase == "edit" and self._current_return():
                hit = self.return_check
                detail += (f"内层提前返回仍可能被外层继续处理。{hit['path']} 第 {hit['caller']} 行接收"
                           f"未决结果后，第 {hit['caller_use']} 行继续调用 {hit['operation']}。"
                           "保留已判定结果，并检查未决值是否还能安全参与该运算。")
                rule = self.consumer.get("unresolved")
                pair = self.consumer.get("pair")
                if (rule and pair and pair["path"] not in self.edited_sources and self._location_allowed(pair["path"])
                        and rule["line"] in self.source_lines.get(pair["path"], {})):
                    detail += (f"另核对构造阶段的双向比较 {pair['path']} 中的 {rule['handler']}。"
                               "仅在化简时处理会遗漏构造与代入。核对另一种有限表示和题面转换。")
            if self.phase == "edit" and self._current_dispatch_risk():
                detail += ("重新核实双向分派后仍有未决风险。检查辅助函数的类型限制或对向调用能否传播未知，"
                           "覆盖其他有限表示和转换，避免无界枚举。核对上层进入父类前的类型前提。")
            site = self.index_trace.get("confirmed")
            if site and site["path"] not in self.edited_sources and self._location_allowed(site["path"]):
                detail += (f"公开索引方法 {site['method']} 的定义在 {site['path']}:{site['line']}。"
                           "先核对该处附近的变换路径和继承关系，追踪原容器何时被转换。"
                           "区分只选择原数据和改变数值的操作，检查空选择，避免在共享出口一律强制转换。")
        if self.features["related_sources"] and self.phase in {"locate", "edit", "repair"}:
            links = self.memory.links()
            if links:
                detail += f"已读文件间可能的定义与调用（名称、定义文件和行、引用文件和行）{links}。核对职责，无需强制多文件编辑。"
        if self.window is not None:
            ranges = self.window.describe()
            if ranges:
                detail += f"当前可见且未失效的行号（含端点）{ranges}。仅补读缺失区间。"
            if self.phase in {"locate", "edit"}:
                if self.read_sources:
                    detail += "已读可编辑源码 " + "、".join(sorted(self.read_sources)[:8]) + "。"
                if (self.focused or self.phase == "edit") and not self.write_due:
                    if self._can_search():
                        detail += "补读限候选源码文件，可搜索其他定义。"
                    elif self.focused_reads >= self.read_limit:
                        detail += "补读配额已用完，不能再读或搜索。"
                    else:
                        detail += "只能补读候选源码文件，不可继续搜索或列目录。"
        if self.steps_used == self.recovery_step:
            reason = {"connection": "连接中断", "timeout": "超时",
                      "blank": "连续返回空白正文"}[self.request_failures[-1]["reason"]]
            detail += f"上次请求{reason}，未执行动作。仅一次恢复机会，依据保留证据给出一个精简合法动作。"
        if self.reserve_variants and self.phase in {"locate", "edit"}:
            left = min(budget.remaining_steps, budget.remaining_actions)
            first, _, verify = self._write_windows()
            if self.write_due:
                if self.correcting:
                    detail = "根据已见反例立即写入一次修正，控制器随后复测。"
                else:
                    detail = "进入写入窗口，只做实质编辑" + ("或移交测试。" if self.revision else "，避免只加导入。")
            elif not self.revision and self.read_sources:
                remaining_reads = max(0, left-first)
                if "write_at" in self.timing:
                    remaining_reads = min(remaining_reads, max(0, self.timing["write_at"] - self.location_actions))
                    detail += "分派和上层调用已有源码依据。仅补全缺失的接口信息，优先写入可测试的修改。"
                elif self.iterative:
                    remaining_reads = min(remaining_reads, max(0, 26-self.location_actions))
                detail += f"初次写入前最多还可探索 {remaining_reads} 个动作。"
            if not self.correcting:
                reserve = verify - (2 if self._pending_edits() else 0)
                remaining_edits = max(1, left-reserve)
                if self.first_edit_step and (self.iterative or "ready_step" in self.timing):
                    end = self.first_edit_step + 6 + (2 if self._pending_edits() else 0)
                    remaining_edits = min(remaining_edits, max(1, end-self.steps_used))
                detail += f"首次验证前最多剩 {remaining_edits} 个动作，优先把相关逻辑和导入一起提交。"
            if self._timed_challenge():
                detail += f"剩余约 {int(budget.remaining_seconds)} 秒，需保留同目标复测、公开变体及回归。"
        return (f"控制阶段 {self.phase}。{remaining}{detail}{self._edit_advice()}{self._consumer_advice(task)}"
                f"{self._namespace_advice()}{self._first_edit_advice()}{self._warning_advice()}{self._cross_file_advice()}")

    def _inspection_options(self, budget, used):
        if len(self.rounds) != 1 or not self._repair_can_inspect(budget, used):
            return {}
        if (self._timed_challenge() and
                budget.remaining_seconds <= 2 * self.model_timeout + 4 * budget.test_timeout):
            return {}
        if (self.rounds[-1].get("partial") and self._linked_caller()
                and min(budget.remaining_steps, budget.remaining_actions) <= 6):
            return {}
        remaining = {k: cap - self.repair_inspections[k] for k, cap in REPAIR_INSPECTION_LIMITS.items()}
        if self.expanded_at is not None:
            remaining["source"] = 4 - self.repair_inspections["source"]
        available = dict(test=bool(self._repair_test_files()),
                         source=bool(self.candidates or self.rounds[-1].get("trace_frame")),
                         diff=self.can_show_diff)
        return {key: n for key, n in remaining.items() if n > 0 and available[key]}

    def inspection_cap(self, history, offered):
        """Bound open exploration using only evidence available before the request."""
        if (not self.features["read_budget"] or not offered or not history
                or self.phase != "locate" or self.focused or self.steps_used == self.recovery_step):
            return None
        last = history[-1]
        if (last.get("action", {}).get("tool") not in LOCATE_TOOLS
                or not last.get("observation", {}).get("ok")):
            return None
        if not EDIT_TOOLS.intersection(offered):
            return 2048
        # Extending exploration must not reduce the space for a late first edit.
        if self.expanded_at is not None and self.location_actions >= LOCATE_ACTIONS:
            return None
        # A mixed decision can still edit. Leave room and allow the normal
        # single truncation retry to restore the full cap after a budget check.
        used = (last.get("llm") or {}).get("completion_tokens", 0)
        return 8192 if used >= 8192 else 12288

    def prompt_tools(self, budget, used):
        if not self.features["phase_tools"]:
            return None
        if self.phase == "review":
            allowed = {"replace_text", "edit_lines"}
            if self.review_kind:
                allowed.add("run_visible_tests")
        elif self.phase == "verify":
            allowed = {"run_visible_tests"}
        elif self.phase == "repair":
            options = self._inspection_options(budget, used)
            allowed = set(EDIT_TOOLS)
            if self.rounds[-1].get("warning") or self.rounds[-1].get("failed_call"):
                allowed.discard("create_file")
            if "test" in options:
                allowed.update(REPAIR_TEST_TOOLS)
            if "source" in options:
                allowed.add("read_lines")
            if "diff" in options:
                allowed.add("show_diff")
        else:
            allowed = {"finish"}
            if self.phase == "locate" and not self.focused:
                allowed.update(LOCATE_TOOLS)
            elif self.focused_reads < self.read_limit and self.candidates:
                allowed.add("read_lines")
            if self._can_search():
                allowed.update(SEARCH_TOOLS)
            if self.phase == "edit" and self.can_show_diff:
                allowed.add("show_diff")
            if self.revision or (self.phase == "locate" and self.precheck_step is None):
                allowed.add("run_visible_tests")
            if self.read_sources:
                allowed.update(EDIT_TOOLS)
        if self.write_due and self.phase in {"locate", "edit"}:
            allowed -= LOCATE_TOOLS | {"show_diff", "finish"}
        return [name for name in self.enabled_specs if name in allowed]

    def _focused_next(self):
        options = []
        if self.read_sources:
            paths = "、".join(sorted(self.read_sources)[:3])
            options.append(f"现在可以用编辑工具修改已读源码 {paths}。")
        if self._can_search():
            options.append(f"允许再搜索 {(6 if self.extended else 3)-self.searches} 次，优先追踪尚未覆盖的定义或调用点。")
        remaining_reads = self.read_limit - self.focused_reads
        if remaining_reads and self.candidates:
            paths = "、".join(sorted(self.candidates)[:6])
            options.append(f"还可对 {paths} 执行 {remaining_reads} 次 read_lines，指定未读过的起止行。")
        if self.revision:
            targets = self._prioritized_targets()
            if targets:
                options.append("可以用 run_visible_tests 移交验证。控制器会先运行 " + "、".join(targets) + "。")
            else:
                options.append("已有源码修改，可以选择 run_visible_tests，或请求移交验证。")
        return "".join(options) or "尚无可编辑的已读证据，可以用 finish 结束本次尝试。"

    def _repair_can_inspect(self, budget, used):
        if self.check_reserve:
            try:
                self.check_reserve(self.last_request_estimate)
            except PolicyBudgetExceeded:
                return False
        return (min(budget.remaining_steps, budget.remaining_actions) >= 3
                and budget.remaining_seconds >= self.test_args["timeout_seconds"] + self.model_timeout
                and (self.max_total_tokens is None or
                     used + self.last_request_estimate <= self.max_total_tokens))

    def _repair_test_files(self):
        paths = (self._normalized_test_target(target).partition("::")[0]
                 for target in self.test_args["paths"])
        return tuple(dict.fromkeys(path for path in paths
                                   if PUBLIC_TEST_FILE.fullmatch(path) and self.is_readable_file(path)))

    def _repair_inspection(self, action):
        if action.tool == "show_diff" and self.can_show_diff:
            return "diff"
        path = action.args.get("path")
        if (action.tool in REPAIR_TEST_TOOLS and isinstance(path, str)
                and self._normalized_test_target(path) in self._repair_test_files()):
            return "test"
        if self._known_read(action) or self._frame_read(action):
            return "source"
        return None

    def _frame_read(self, action):
        if not self.rounds:
            return False
        frame = self.rounds[-1].get("trace_frame")
        return bool(frame_read(action, frame) and self._location_allowed(frame["path"]))

    def _repair_next(self, budget, used):
        detail = "根据可见失败定向修改源码。成功修改后，控制器按原目标和时限复测。"
        targets = "、".join(self.test_args["paths"][:MAX_FALLBACK_TARGETS])
        detail += f"实际执行的失败目标为 {targets}。"
        if self.edited_sources:
            paths = "、".join(sorted(self.edited_sources)[:3])
            detail += f"已修改的源码文件为 {paths}。"
        repair = self.rounds[-1]
        boundary = repair.get("type_boundary")
        if boundary and self._location_allowed(boundary["path"]):
            detail += (f"外部调用类型冲突。末个项目调用在 {boundary['path']}:{boundary['line']} "
                       f"{boundary['function']} 内的 {boundary['statement']}。"
                       "优先检查传入这个调用之前的数据转换，区分共享函数的不同用途，保留题面要求的原类型。")
        if repair.get("partial"):
            partial = repair["partial"]
            detail += (f"已修复 {partial['fixed']}，保留其行为。剩余 {partial['remaining']}。"
                       "按剩余操作的调用链核对输入类型和返回值，修正后将重跑全部原用例。")
        frame = repair.get("trace_frame")
        if frame:
            detail += f"公开异常栈定位到 {frame['path']}:{frame['line']}，函数 {frame['function']}。"
            if repair.get("trace_read"):
                detail += "已补读调用点，核对调用方要求的类型和返回值，避免改变无关基类行为。"
        if repair.get("warning"):
            detail += (f"原始警告 {repair['warning']['warnings']}。核对发出警告前的分支，"
                       "修正业务判断并保留正常诊断。不要过滤警告、替换日志处理器或新增启动钩子。")
            if repair.get("read_ok") and repair.get("read_args"):
                detail += f"已重读警告发出位置 {repair['read_args']}，优先使用该段的当前源码。"
        for case in self.failed_test_cases:
            diagnostic = case.get("diagnostic", {})
            error = diagnostic.get("exception")
            if self.features["compact_evidence"] and diagnostic.get("complete"):
                message = error or ("见原始警告" if repair.get("warning") else diagnostic.get("body"))
            else:
                message = None
            detail += f"\n公开测试 {case['name']} 的断言输出为 {message or case['message']}"
            if repair.get("partial") and error:
                detail += "。异常对象可能已随上次修改变化，检查剩余操作如何处理这个对象。"
            elif repair.get("failed_call"):
                detail += self._call_hint(repair["failed_call"])
            elif diagnostic.get("complete") and error and error.startswith("AttributeError:"):
                detail += f"\n异常 {error}。核对当前调用顺序与属性首次赋值位置，确认该路径已完成初始化。"
        if len(self.rounds) >= 2:
            if repair["reason"] == "restored_group":
                return (detail + "已消除新增异常，但整组原始断言重现。保留异常修复，"
                        "回到上一处修改的上游检查共同分支，避免只改最后一步。"
                        "补读已结束，仅可编辑源码，随后按原参数复测全部用例。")
            hits = self.rounds[-1]["locations"]
            edits = sorted(EDIT_TOOLS & self.enabled_specs.keys())
            context = {"restored_failure": "修正后原始公开故障再次出现，复核新改动及其下游。",
                       "repeat_type_error": "同一外部调用仍有相同类型错误，按刚读到的实际调用位置修正。",
                       "warning_exception": "原警告消失后暴露模块异常。保留上轮修复，只纠正当前调用。",
                       "partial_exception": "上轮修改引入新异常。先纠正刚改的调用或撤销多余改动，保留已通过项。",
                       "warning_lost": "警告消失但返回码仍失败。修正原发出点，撤销掩盖诊断的改动。",
                       "partial_progress": "仅处理剩余失败，保留已通过的行为。"
                       }.get(repair["reason"], "同一诊断仍在，优先检查此前未改的发出点。")
            if len({hit["path"] for hit in hits}) > 1:
                context += "同文案对应多个位置，按调用路径核对是否需要在一次补丁中同步修改。"
            label = "第二轮" if len(self.rounds) == 2 else f"第 {len(self.rounds)} 轮"
            return (detail + f"{label}：{context}当前已读位置（邻近发出语句、文案长度、修改关联）：{hits}。"
                    f"补读已结束，仅可用 {edits} 修改源码；需保留一次同目标复测。")
        remaining = self._inspection_options(budget, used)
        if not remaining:
            return detail + "检查额度已用尽或已预留给复测。下一步只能定向编辑。"
        files = self._repair_test_files()
        if remaining.get("test") and files:
            paths = "、".join(files[:3])
            detail += f"还可对失败测试目标 {paths} 定向查看 {remaining['test']} 次，例如指定该路径和行号的 read_lines。"
            if not remaining.get("source"):
                detail += "源码补读已用完，所有读或搜索工具仅可指定上述测试文件。"
        if remaining.get("source"):
            paths = "、".join(sorted(self.candidates)[:5])
            if frame:
                line = frame["line"]
                detail += (f"优先用 read_lines 读取 {frame['path']} 第 {max(1,line-20)} 至 {line+20} 行。"
                           "仅允许包含栈帧且不超过 61 行的范围，与已读源码共用一次补读。")
            elif paths:
                detail += f"还可对已读源码 {paths} 补读一次。"
        if remaining.get("diff"):
            detail += "还可用 show_diff 查看一次当前补丁。"
        return detail

    def _review_room(self, budget, used):
        """Reserve the next decision and keep verification and repair affordable."""
        estimate = self.last_request_estimate + 2048
        reserve = estimate + max(VERIFY_TOKENS, 2 * estimate)
        if (self.last_request_estimate <= 0 or budget.remaining_steps <= VERIFY_STEPS + 2
                or budget.remaining_actions <= VERIFY_ACTIONS + 1
                or budget.remaining_seconds <= self._time_reserve(budget) + 2 * self.model_timeout
                or (self.max_total_tokens is not None and used + reserve > self.max_total_tokens)):
            return False
        if self.check_reserve:
            try:
                self.check_reserve(reserve)
            except PolicyBudgetExceeded:
                return False
        return True

    def _helper_review(self, budget, used):
        """A single chance to address an uncovered path before the first verification."""
        if self.features["caller_review"] and self.features["static_review"] and self._current_dispatch_risk():
            return None
        if (not self.features["helper_dispatch"] or not self.features["dispatch_guidance"]
                or self.phase != "edit" or not self.dispatch_checks or self.review_issues
                or len(self.test_history) != 1 or self.edits >= self.edit_limit
                or self.steps_used == self.recovery_step or self.blocked_edits):
            return None
        check = self.dispatch_checks[-1]
        chain = check.get("consumer_chain")
        if (not chain or "invalidated_step" in check or "review_step" in check
                or not self._location_allowed(check["path"])
                or current_caller_chain(self.consumer, self.source_lines, self._location_allowed) != chain):
            return None
        check["review_step"] = self.steps_used
        check["held"] = self._review_room(budget, used)
        if not check["held"]:
            return None
        self.blocked_edits.append(dict(step=self.steps_used, reason="helper_review", tool="run_visible_tests"))
        return (f"验证前复核一次。{check['helper']['name']} 有未决出口，原调用路径尚未修改。"
                + self._chain_hint(chain) + "若已覆盖该路径或证据不足，可直接再次请求验证。")

    def _guard_review(self, action, budget, used):
        """One optional reconsideration, with the original edit still permitted next time."""
        self._guard_proposal = None
        if (not self.features["guard_review"] or self.revision or self.phase not in {"locate", "edit"}
                or self.steps_used == self.recovery_step or action.tool not in self.enabled_specs
                or action.tool not in {"replace_text", "edit_lines", "apply_patch"}):
            return None
        chain = consumer_chain(self.consumer, self.source_lines, self._location_allowed)
        if not chain or not local_guard(action, chain, self.source_lines):
            return None
        self._guard_proposal = dict(step=self.steps_used, path=chain["path"], line=chain["site"])
        if "guard" in self.consumer_checks:
            return None
        room = self._review_room(budget, used)
        self.consumer_checks["guard"] = dict(step=self.steps_used, held=room)
        if not room:
            return None
        self._guard_proposal = None
        self.blocked_edits.append(dict(step=self.steps_used, reason="local_guard", tool=action.tool))
        return ("本次只给出错的调用增加局部条件，暂缓写入一次。" + self._chain_hint(chain)
                + "请调整修改范围，或确认其他路径安全后重提原修改。")

    def _iteration_check(self, action, budget, used):
        if (not self.features["iteration_review"] or self.iteration_review or self.blocked_edits
                or self.revision or self.phase != "locate" or self.steps_used == self.recovery_step
                or not self.consumer or not self.consumer.get("read_ok") or action.tool not in self.enabled_specs
                or not self._location_allowed(self.consumer["frame"]["path"])):
            return None
        check = iteration_risk(action, self.source_lines, self._location_allowed)
        if not check:
            return None
        room = self._review_room(budget, used)
        self.iteration_review = dict(check, step=self.steps_used, held=room)
        if not room:
            return None
        self.blocked_edits.append(dict(step=self.steps_used, reason="iteration_review", tool=action.tool))
        return (f"复核迭代元素协议。暂缓一次。新增 {check['function']} 直接把迭代元素传入 "
                f"{check['peer']}.{check['method']}，但 {check['path']} 第 {check['site']} 行同名方法"
                f"先访问参数的 {check['attribute']}，第 {check['iterator']} 行定义迭代器。"
                "检查原生元组等值是否需要通过公开入口转换。限制适用类型，区分有限和可迭代，"
                "其余情况保留原有分派。检查同型和混合输入。确认安全时可重提。")

    def _registry_review(self, action, budget, used):
        names, truth = self.features["registry_review"], self.features["truth_review"]
        if (not (names or truth) or not self.consumer or not self.consumer.get("read_ok")
                or not self.consumer.get("unresolved") or self.registry_check or self.blocked_edits
                or self.phase not in {"locate", "edit"} or self.steps_used == self.recovery_step
                or action.tool not in {"edit_lines", "replace_text"} or action.tool not in self.enabled_specs):
            return None
        path = action.args["path"]
        if (path in self.edited_sources or not self._location_allowed(path)
                or not self._location_allowed(self.consumer["frame"]["path"])):
            return None
        hit = registry_risk(action, self.consumer["types"], self.source_lines.get(path, {}),
                            self.source_totals.get(path), names=names, truth=truth)
        if not hit:
            return None
        self.registry_check = dict(hit, step=self.steps_used, held=self._review_room(budget, used))
        if not self.registry_check["held"]:
            return None
        self.blocked_edits.append(dict(step=self.steps_used, reason="registry_review", tool=action.tool))
        hint = f"暂缓本次写入一次。{path} 已有分派共用 {hit['handler']}，例如第 {hit['line']} 行。"
        if hit.get("different"):
            hint += (f"核对注册名。新增定义 {hit['different']} 与原入口不同，按名称注册时原调用不会进入新规则。"
                     "先核对现有调用和注册机制，再调整两个方向的定义。")
        if hit.get("reductions"):
            hint += (f"检查三值逻辑。已有规则可返回未知，新增 {hit['reductions']} 会强制取真值。"
                     "检查符号条件会否被误判为真，或抛出异常。")
            if hit["imports"]:
                hint += f"核对文件中已有的 {hit['imports']}，区分每项归一化和整体聚合。"
            hint += "仅在规模已知且可迭代时枚举，保留未知，检查代入后能否分别得到真和假。"
        return hint + "请提交完整修订。若确认安全，可重提原操作。"

    def reject(self, action, history, history_limit, budget, used):
        """Return a reason if the proposed action must not be dispatched."""
        tool = action.tool
        if self.phase == "review":
            self.review_attempt = dict(step=self.steps_used, issues=dict(self.review_issues))
            if self.review_kind and (tool == "run_visible_tests"
                                     or (self.review_kind == "linked_repair" and not self._linked_caller())
                                     or (self.review_kind == "caller" and not self._current_dispatch_risk())
                                     or (self.review_kind == "returned" and not self._current_return())
                                     or not all(self._location_allowed(p) for p in self.review_issues)):
                self._transition("verify", "review_declined")
                return "保留当前修改，按原目标验证。"
            if (tool not in {"edit_lines", "replace_text"} or not isinstance(action.args.get("path"), str)
                    or action.args["path"] not in self.review_issues):
                self._transition("verify", "review_declined")
                return "静态检查仅允许一次修改所报告的文件。"
        spec = self.enabled_specs.get(tool)
        if spec:
            schema = spec["args"]
            invalid = invalid_arguments(tool, action.args, schema)
            bad_hunk = (self.features["patch_feedback"] and tool == "apply_patch"
                        and self.phase in {"locate", "edit", "repair"}
                        and isinstance(action.args.get("patch"), str)
                        and re.search(r"(?m)^@@[ \t]*\r?$", action.args["patch"]))
            if invalid or bad_hunk:
                if self.phase == "review":
                    self._transition("verify", "review_invalid")
                if self.phase == "repair":
                    self.parameter_errors += 1
                    if self.parameter_errors > 1:
                        self.stop_reason = "修正阶段参数纠错次数耗尽。"
                hint = f"{tool} 参数错误 {invalid}，仅接受 {schema}。按声明补齐或删除额外参数后重试。" if invalid else ""
                if tool == "read_lines":
                    hint += "行号从 1 起且 end >= start。"
                if self.features["patch_feedback"] and "note" in invalid:
                    hint += "note 与 args 同级，不能放在 args 内。"
                if bad_hunk:
                    hint += "补丁缺少行号和行数。每段需 @@ -起始行,旧行数 +起始行,新行数 @@，或改用唯一片段 replace_text。"
                return hint
        if (self.correcting and self.phase == "edit" and self.features["edit_context"]
                and self._challenge_review() and not self.edit_context.challenged
                and budget.remaining_steps >= 6 and budget.remaining_actions >= 4
                and budget.remaining_seconds >= self._time_reserve(budget) + 2*self.model_timeout):
            path = self.consumer["pair"]["path"]
            if self._location_allowed(path) and self.edit_context.repeated_dispatch(action, path):
                self.edit_context.challenged = True
                self.blocked_edits.append(dict(step=self.steps_used, reason="duplicate_dispatch", tool=tool))
                return "该追加补丁通过别名重复注册了同一分派。请就地替换原规则，同时核对未决分支，避免覆盖前一个实现。"
        if (self.write_due and self.phase in {"locate", "edit"}
                and tool in LOCATE_TOOLS | {"show_diff", "finish"}):
            return "已预留公开变体及复测额度，请使用已读证据编辑，修改后可以移交验证。"
        if self.correcting and self.phase == "edit" and tool in {"finish", "run_visible_tests"}:
            self.correcting = False
            self._transition("regression", "variant_declined")
            return "保留已验证的修改，继续原公开回归。"
        if (self.phase in {"locate", "edit"} and self.challenged_method == (tool, action.args, self.revision)):
            self.blocked_edits.append(dict(step=self.steps_used, reason="unchanged_method", tool=tool))
            return ("刚才的修改原样重发，未获得新证据。优先修改已读分派规则，"
                    "或在可用读取额度内补读调用方或相关实现中尚未查看的行后重新判断。")
        if (self.consumer and self.consumer["read_ok"] and "challenge_step" not in self.consumer
                and self.phase in {"locate", "edit"} and spec and adds_missing_method(action, self.consumer)
                and min(budget.remaining_actions, budget.remaining_steps) > VERIFY_ACTIONS + 1
                and budget.remaining_seconds > self._time_reserve(budget) + self.model_timeout):
            self.consumer["challenge_step"] = self.steps_used
            self.blocked_edits.append(dict(step=self.steps_used, reason="consumer_review", tool=tool))
            if self.consumer.get("handlers"):
                self.challenged_method = (tool, dict(action.args), self.revision)
                return ("暂缓在其他文件新增同名方法。已发现专用分派，优先修正对应类型组合。"
                        "若确需扩展公共接口，须补读调用方或相关实现中尚未查看的行后再提交相同修改。")
            return ("暂缓在其他文件新增同名方法。检查调用方的类型假设和已有专用规则，"
                    "优先修正错误分派。若确需扩展公共接口，核对其他调用者的行为后可再次提交。")
        if tool == "read_lines" and self.window is None:
            key = self._read_key(action.args)
            for previous in history[-history_limit:]:
                if (previous.get("source_revision") == self.revision and
                        previous["action"]["tool"] == tool and
                        self._read_key(previous["action"]["args"]) == key and
                        previous["observation"].get("ok")):
                    detail = f"相同版本和范围已在步骤 {previous['step']} 读取，请使用已有结果。"
                    if self.phase == "repair":
                        return detail + self._repair_next(budget, used)
                    if self.focused or self.phase == "edit":
                        return detail + self._focused_next()
                    return detail
        if self.phase == "repair":
            if tool in EDIT_TOOLS:
                if self.features["warning_guard"] and (self.rounds[-1].get("warning")
                                                       or self.rounds[-1].get("failed_call")):
                    blocked = masking_edit(action)
                    if blocked:
                        self.blocked_edits.append(dict(step=self.steps_used, reason=blocked, tool=tool))
                        return "不能通过启动钩子或日志过滤隐藏现有诊断。请直接修正发出警告的源码分支。"
                return None
            if len(self.rounds) >= 2:
                return self._repair_next(budget, used)
            inspection = self._repair_inspection(action)
            if inspection in self._inspection_options(budget, used):
                return None
            if self.features["compact_evidence"]:
                return "当前修正阶段不能执行此操作。请遵守本步剩余检查范围，或直接定向修改。"
            return "当前修正阶段不能执行此操作。" + self._repair_next(budget, used)
        if self.phase == "review":
            if (self.review_kind in REPAIR_REVIEWS and self.features["warning_guard"]
                    and (self.rounds[-1].get("warning") or self.rounds[-1].get("failed_call"))
                    and masking_edit(action)):
                self._transition("verify", "review_declined")
                return "不能隐藏已有诊断，按原目标复测。"
            return None
        if tool == "finish":
            if self.phase in {"locate", "edit"} and not self.revision:
                return None
            if self.phase == "edit" and self.revision:
                self._transition("verify", "finish_requested")
            return "冻结前先验证当前源码修改。"
        if tool == "run_visible_tests":
            if self.phase == "locate" and self.precheck_step is not None:
                return "改前测试已尝试，请继续定位或编辑。"
            if self.phase == "edit":
                if not self.revision:
                    return "还没有有效源码修改。"
                hold = self._helper_review(budget, used)
                if hold:
                    return hold
                self._transition("verify", "test_requested")
                if self.phase == "review":
                    self.pending_test = action
                    return "先处理编辑检查发现的问题，再验证当前源码。"
                if self._prioritized_targets():
                    return "控制器将优先执行任务配置的公开复现。"
                if self.test_args:
                    return "验证使用已执行的公开目标，由控制器安排。"
            timeout = action.args.get("timeout_seconds")
            if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and timeout > 0:
                test_time = min(timeout, budget.test_timeout)
            else:
                test_time = budget.test_timeout
            needed = test_time + (self._time_reserve(budget) if self.phase == "locate" else 0)
            if budget.remaining_seconds < needed:
                return "当前测试会占用已预留的验证时间。"
            return None
        if self.phase == "verify":
            return "请选择一个现有公开测试进行验证。"
        if tool in EDIT_TOOLS:
            if not self.read_sources:
                return "编辑前需读取至少一个候选源码位置。"
            hold = (self._iteration_check(action, budget, used) or self._guard_review(action, budget, used)
                    or self._registry_review(action, budget, used))
            if hold:
                return hold
            if self.phase == "locate":
                self._transition("edit", "source_edit_requested")
            return None
        if self.focused or self.phase == "edit":
            if (self.correcting and self.features["counterexample_read"] and self.variant_target
                    and tool == "read_lines" and action.args.get("path") == self.variant_target.partition("::")[0]
                    and self.focused_reads < self.read_limit and self._variant_readable()):
                return None
            if self._can_search() and tool in SEARCH_TOOLS:
                return None
            if self._known_read(action) and self.focused_reads < self.read_limit:
                return None
            if tool == "show_diff" and self.phase == "edit":
                return None
            return "定位额度已收紧。" + self._focused_next()
        return None

    def _cached_excerpt(self, path, first, last):
        if not (1 <= first <= last <= first + 119 and self._location_allowed(path)):
            return None
        rows = self.source_lines.get(path, {})
        lines = []
        for n in range(first, last + 1):
            line = rows.get(n)
            if line is None or len(line) >= 500 or "\n" in line or "\r" in line:
                return None
            lines.append(f"{n}|{line}")
        body = "\n".join(lines)
        return body if len(body) <= 3600 else None

    def refine_read(self, action, decision):
        """Run after phase and parameter validation. Never broaden a requested read."""
        if self.window is None or action.tool != "read_lines":
            return None
        coverage = self.window.missing(action.args)
        if (self.handoff and self.phase in {"locate", "edit"} and (not coverage or coverage[0])):
            path = action.args["path"]
            first = action.args.get("start", 1)
            last = action.args.get("end", self.source_totals.get(path))
            if (last and self._cached_excerpt(path, first, last)
                    and (not self._requested_span or self._requested_span[1:] != (path, first, last))):
                self._requested_span = (self.steps_used, path, first, last)
                decision.update(read_resolution="recalled", requested_args=dict(action.args))
                return "当前版本已完整读取，下一轮提示将重显该范围，不计工具动作。"
        if coverage is None:
            return None
        gaps, step = coverage
        decision["requested_args"] = dict(action.args)
        if not gaps:
            decision["read_resolution"] = "already_visible"
            return f"该范围已在当前上下文展示（含步骤 {step}），请直接使用已有源码。"
        if self.phase == "repair" and self._frame_read(action):
            anchor = self.rounds[-1]["trace_frame"]["line"]
            gaps = [gap for gap in gaps if gap[0] <= anchor <= gap[1]]
            if not gaps:
                decision["read_resolution"] = "already_visible"
                return "当前异常栈行已显示，请使用该调用点的证据。"
        start, end = gaps[0]
        decision.update(read_resolution="narrowed", missing_ranges=gaps)
        action.args = dict(action.args, start=start, end=end)
        return None

    def direct_test(self, action, budget, decision):
        """Resolve a verified handoff in this step, leaving review and repair intact."""
        if (not self.features["direct_verify"] or action.tool != "run_visible_tests"
                or self.phase != "verify" or not self.revision
                or budget.remaining_actions < 1 or budget.remaining_seconds < budget.test_timeout):
            return None
        targets = self._prioritized_targets()
        if len(targets) != 1:
            return None
        self.prioritized_test_step = self.steps_used
        decision.update(direct_verify=True, requested_args=action.args)
        return Action("run_visible_tests", dict(paths=list(targets), timeout_seconds=budget.test_timeout),
                      "验证", note=action.note)

    @staticmethod
    def _read_key(args):
        return args.get("path"), args.get("start", 1), args.get("end")

    def _known_read(self, action):
        path = action.args.get("path")
        return action.tool == "read_lines" and isinstance(path, str) and path in self.candidates

    def _is_source(self, path):
        if re.search(r"(^|/)(tests?(/|$)|test_[^/]+$|[^/]+_test\.py$)", path):
            return False
        targets = self.test_args["paths"] if self.test_args else ()
        return all(self._normalized_test_target(target).partition("::")[0] != path
                   for target in (*self.visible_test_targets, *targets))

    def _observe_consumer(self, tool, result, step):
        review = self.consumer
        if not review or self.phase not in {"locate", "edit"}:
            return
        if (self.features["dispatch_probe"] and self.phase == "locate" and not self.revision
                and self.variant_target and review["read_ok"] and len(review.get("types", ())) >= 2
                and not review.get("query") and not review.get("lead")
                and tool in {"search_text", "search_regex", "find_symbol", "list_files"}):
            lead = dispatch_lead(result, self.source_lines, self._location_allowed)
            if lead:
                review.update(lead=lead, lead_observed=step)
        if step == review.get("search_step") and tool == "search_regex":
            review["pair"] = paired_rules(review, result, self._location_allowed)
            if review["pair"] and review.get("lead_confirmed"):
                review["pair_lines"] = [row["line"] for row in result.get("matches", ())
                                        if row["path"] == review["pair"]["path"]]
            review["rules"] = list(dict.fromkeys(
                f"{row['path']}:{row['line']}" for row in result.get("matches", ())
                if self._location_allowed(row["path"])))[:8]
        if tool != "read_lines" or not result.get("lines") or not self._location_allowed(result["path"]):
            return
        caller = review.get("caller")
        if (caller and not self.revision and result["path"] == caller["path"]
                and any(row["line"] == caller["line"] for row in result["lines"])):
            if "caller_read_step" not in review:
                previous = self.source_lines.get(result["path"], {})
                review.update(caller_read_step=step,
                              caller_new_lines=len({row["line"] for row in result["lines"]} - previous.keys()))
        if self.challenged_method:
            _, proposed, _ = self.challenged_method
            related = (review["frame"]["path"], review["pair"]["path"], proposed.get("path"))
            if result["path"] in related and any(
                    row["line"] not in self.source_lines.get(result["path"], {}) for row in result["lines"]):
                review["new_evidence_step"] = step
                self.challenged_method = None
        if step == review.get("pair_step") and result["path"] == review["pair"]["path"]:
            review["handlers"] = sorted({match[1] for row in result["lines"]
                                         if (match := re.match(r"def (\w+)\(", row["text"]))})[:6]
            if self.features["fallback_review"]:
                rule = unresolved_rule(review, result["lines"])
                if rule:
                    review["unresolved"] = rule
        site = review["frame"]
        if result["path"] == site["path"] and not review["read_ok"]:
            for row in result["lines"]:
                if row["line"] == site["line"] and re.search(
                        r"\." + re.escape(review["attribute"]) + r"\s*\(", row["text"]):
                    review.update(read_ok=True, observed_step=step, statement=row["text"].strip()[:200])
        if review["read_ok"] and not review.get("query"):
            review["query"] = dispatch_query(review, result["path"], result["lines"])
            if step == review.get("lead_step"):
                review["lead_confirmed"] = bool(review["query"])

    def _recognize_cached_rule(self, step, tool, result):
        review = self.consumer
        if (not self.features["observed_rules"] or not self.features["fallback_review"]
                or self.revision or not review or not review.get("pair") or self.phase != "locate"):
            return
        path = review["pair"]["path"]
        if not (step == review.get("search_step") or (tool == "read_lines" and result.get("path") == path)):
            return
        rows = self.source_lines.get(path)
        if not rows or not self._location_allowed(path):
            return
        lines = [dict(line=n, text=text) for n, text in rows.items() if len(text) < 500]
        rule = unresolved_rule(review, lines, unique=True)
        if not rule:
            review.pop("unresolved", None)
            review.pop("cached_rule_step", None)
            return
        if rule != review.get("unresolved") or step != review.get("pair_step"):
            review.update(unresolved=rule, cached_rule_step=step, handlers=[rule["handler"]])

    def _observe_index(self, action, result, step):
        if (not self.features["method_origin"] or not self.baseline or not self.behavior_target
                or self.phase != "locate" or (self.focused and not (
                    self.features["selector_origin"] and self.index_trace)) or self.revision or not self.test_history
                or self.test_history[0].get("passed") != 1):
            return
        path = self._normalized_test_target(self.behavior_target).partition("::")[0]
        if (action.tool == "read_lines" and result.get("path") == action.args.get("path") == path
                and not self.index_trace and self.is_readable_file(path)):
            self._index = index_method(result)
        elif (self.features["selector_origin"] and action.tool == "search_text" and self._index
              and not self.index_trace and self.location_actions <= self.locate_actions-2
              and {"search_regex", "read_lines"} <= self.enabled_specs.keys()):
            self._lookup = text_class_search(self._index, action.args, result, self._location_allowed)
            if self._lookup:
                self.index_trace.update(class_step=step, origin="search_text")
        elif (action.tool == "find_symbol" and self._index and not self.index_trace
              and self.location_actions <= self.locate_actions-2
              and {"search_regex", "read_lines"} <= self.enabled_specs.keys()):
            self._lookup = method_search(self._index, action.args, result, self._location_allowed)
            if self._lookup:
                self.index_trace["class_step"] = step
        elif action.tool == "search_regex" and self.index_trace.get("search_regex") == step:
            self._lookup = method_read(action, result, self._location_allowed)
            if self._lookup:
                self._index_hit = result["matches"][0]
                hit = self._index_hit
                if hit["line"] in self.source_lines.get(hit["path"], {}):
                    self._lookup = None
                    if (self.features["selector_origin"] and self._location_allowed(hit["path"])
                            and self.source_lines[hit["path"]][hit["line"]] == hit["text"]):
                        self.index_trace["confirmed"] = dict(path=hit["path"], line=hit["line"],
                                                             method=self._index[1])
        elif action.tool == "read_lines" and self.index_trace.get("read_lines") == step:
            hit = self._index_hit
            if (hit["path"] == result.get("path") and self._location_allowed(hit["path"])
                    and any(row == {"line": hit["line"], "text": hit["text"]} for row in result["lines"])):
                self.index_trace["confirmed"] = dict(path=hit["path"], line=hit["line"], method=self._index[1])

    def observe(self, action, observation, step, budget):
        tool = action.tool
        if self.iterative and self.correcting and self.variants and tool in LOCATE_TOOLS | {"show_diff"}:
            last = self.variants[-1]
            if step == last.get("outer_read"):
                if (observation.get("ok") and self._challenge_review() and last["revision"] == self.revision
                        and self._location_allowed(self.consumer["caller"]["path"])):
                    outer = refreshed_caller(self.consumer["caller"], observation.get("result", {}))
                    if outer:
                        last["outer"] = outer
            elif step != self.variant_read_step:
                last["inspections"] = last.get("inspections", 0) + 1
        if (self.features["split_edits"] and self._challenge_review() and tool == "apply_patch"
                and self.phase in {"locate", "edit"} and not self.correcting and not observation.get("ok")
                and observation.get("kind") == "tool" and not observation.get("source_changes")):
            paths = failed_files(action, self.source_lines, self._location_allowed)
            if paths:
                self.pending_files.update(paths)
                self.split_history.append(dict(step=step, failed=paths))
        if self.phase == "locate" and tool != "finish":
            self.location_actions += 1
        if self.phase == "repair":
            inspection = self._repair_inspection(action)
            repair = self.rounds[-1]
            if self._frame_read(action) and observation.get("ok"):
                result = observation.get("result") or {}
                if (result.get("path") == repair["trace_frame"]["path"] and
                        any(row["line"] == repair["trace_frame"]["line"] for row in result.get("lines", ()))):
                    repair["trace_read"] = dict(step=step, args=dict(action.args))
            if self.rounds[-1].get("read_step") == step:
                self.rounds[-1]["read_ok"] = bool(observation.get("ok") and observation["result"].get("lines"))
                pair = repair.get("paired_lookup")
                if pair and repair["read_ok"]:
                    result = observation["result"]
                    fresh = {row["line"]: row["text"] for row in result["lines"]}
                    match = lookup_context(fresh, pair["warning_line"])
                    repair["lookup_confirmed"] = bool(result.get("path") == pair["path"] and match
                                                      and all(pair[k] == v for k,v in match.items()))
                check = repair.get("failed_call")
                if check and (not repair["read_ok"] or not self._location_allowed(check["path"])
                              or not confirmed_call(check, observation["result"])):
                    self.stop_reason = "补读未能确认同一处新增调用。"
                if repair["reason"] == "repeat_type_error":
                    site = repair["type_boundary"]
                    result = observation.get("result") or {}
                    if (not repair["read_ok"] or result.get("path") != site["path"]
                            or not self._location_allowed(site["path"])
                            or not any(r["line"] == site["line"] and r["text"].strip() == site["statement"]
                                       for r in result.get("lines", ()))):
                        self.stop_reason = "补读未能确认类型错误的调用位置。"
            if (inspection is not None and observation.get("ok") and
                    (tool != "read_lines" or observation["result"].get("lines"))):
                self.repair_inspections[inspection] += 1
        elif tool in SEARCH_TOOLS and (self.focused or self.phase == "edit"):
            self.searches += 1
        elif tool == "read_lines" and (self.focused or self.phase == "edit"):
            self.focused_reads += 1
        result = observation.get("result") or {}
        if observation.get("ok") and tool in LOCATE_TOOLS:
            self._observe_index(action, result, step)
            self._observe_consumer(tool, result, step)
            paths = {match.get("path") for key in ("matches", "definitions") for match in result.get(key, [])}
            if tool == "map_repository":
                paths.update(path for path, symbols in result["files"].items() if isinstance(symbols, list) and symbols)
            if tool == "read_lines" and result.get("lines"):
                paths.add(result["path"])
                if (self.features["example_coverage"] and self.probe and not self.revision
                        and self.behavior_target and result["path"] == action.args.get("path")
                        and result["path"] == self._normalized_test_target(self.behavior_target).partition("::")[0]
                        and self.is_readable_file(result["path"])):
                    self._probe_methods = probe_methods(result)
                if self.is_editable_path(result["path"]) and self._is_source(result["path"]):
                    if self.consumer_checks.get("chain", {}).get("guidance_step") == step:
                        self._chain_read = step
                    if type(result.get("total_lines")) is int:
                        self.source_totals[result["path"]] = result["total_lines"]
                    self.read_sources.add(result["path"])
                    self.memory.remember(result["path"], result["lines"])
                    if (self.phase == "repair" and self.features["return_branches"]
                            and result["path"] == action.args.get("path") and result["path"] in self.edited_sources
                            and self._location_allowed(result["path"])):
                        repair = self.rounds[-1]
                        if repair["failure_revision"] == self.revision and "return_check" not in repair:
                            pair = return_branches(repair, result["lines"])
                            if pair:
                                repair["return_check"] = dict(pair, path=result["path"], read_step=step,
                                                              revision=self.revision, guidance_status="unreviewed")
                    if (self.phase == "repair" and self.rounds[-1].get("read_step") == step
                            and not self.rounds[-1].get("trace_frame")):
                        repair = self.rounds[-1]
                        repair["locations"] = self.memory.rank(
                            repair["signature"], self.edited_sources, self._location_allowed, include_hints=False,
                            refresh_changed=repair["reason"] == "restored_failure")
                        repair["refreshed"] = any(hit["path"] == result["path"] for hit in repair["locations"])
            self.candidates.update(path for path in paths - self.candidates
                                   if isinstance(path, str) and self.is_editable_path(path))
            self._expand(step)
            self._recognize_cached_rule(step, tool, result)
        changes = [path for path in observation.get("source_changes", ()) if self._is_source(path)]
        if tool in EDIT_TOOLS and observation.get("ok") and changes:
            if self.pending_files.intersection(changes):
                self.split_history.append(dict(step=step, written=sorted(self.pending_files.intersection(changes))))
                self.pending_files.difference_update(changes)
            if self._challenge_review() and self.features["edit_context"]:
                self.edit_context.update(action, changes, observation.get("python_review", {}),
                                         self.consumer, self.source_lines, self._location_allowed)
            self._observe_return(action, changes, observation.get("python_review", {}), step)
            self._dispatch_change(action, changes, observation.get("python_review", {}), step)
            written = self.consumer_checks.get("guard_written")
            if written and written["path"] in changes:
                self.consumer_checks.pop("guard_written")
            proposal = self._guard_proposal
            if proposal and proposal["step"] == step and changes == [proposal["path"]]:
                change = observation.get("python_review", {}).get(proposal["path"], {})
                if change.get("start") == change.get("end") == proposal["line"] and change.get("delta") == 0:
                    self.consumer_checks["guard_written"] = proposal
            self._guard_proposal = None
            for check in self.dispatch_checks:
                if self.consumer and {check["path"], self.consumer["frame"]["path"]}.intersection(changes):
                    check.setdefault("invalidated_step", step)
                    if check.get("guidance_status") == "unreviewed":
                        check["guidance_status"] = "invalidated"
            # Inspect the accepted change against the pre-edit observations, before invalidation.
            if (self.features["dispatch_review"] and self.consumer and self.consumer.get("unresolved")
                    and not self.dispatch_checks and set(changes) == {self.consumer["pair"]["path"]}
                    and self.consumer["frame"]["path"] not in self.edited_sources):
                rule = current_dispatch(self.consumer, self.source_lines, self._location_allowed)
                if rule:
                    check = mixed_dispatch_check(action, self.consumer, rule, self.source_lines,
                                                 follow_helpers=self.features["helper_dispatch"])
                    if check:
                        if check.get("helper") and self.features["consumer_chain"]:
                            chain = consumer_chain(self.consumer, self.source_lines, self._location_allowed)
                            if chain and chain["path"] != check["path"]:
                                check["consumer_chain"] = chain
                        if (check["type_guard"] or check.get("helper")) and self.features["dispatch_guidance"]:
                            check["guidance_status"] = "unreviewed"
                        self.dispatch_checks.append(dict(check, step=step, revision=self.revision+1, tool=tool))
            for path in changes:
                review = observation.get("python_review", {}).get(path, {})
                self.qualified_calls.pop(path, None)
                total = self.source_totals.pop(path, None)
                if (len(changes) == 1 and (self.features["namespace_advice"] or self.features["warning_exception"])
                        and self._location_allowed(path)):
                    check = qualified_change(action, path, self.source_lines.get(path, {}), total, review)
                    if check:
                        self.qualified_calls[path] = dict(check, step=step)
                self.unused.pop(path, None)
                if self.features["selector_origin"] and self._index and self._location_allowed(path):
                    names = unused_helpers(action, path, self.source_lines.get(path, {}), total, review)
                    if names:
                        self.unused[path] = names
                self.memory.invalidate(path, self.revision, review)
                self.review_issues.pop(path, None)
                if self.features["static_review"] and review.get("findings"):
                    self.review_issues[path] = review["findings"]
            self.revision += 1
            self.edited_sources.update(changes)
            self.candidates.update(changes)
            self.first_edit_step = self.first_edit_step or step
            if self.phase == "repair":
                self.repair_step = self.repair_step or step
                self.rounds[-1].update(edit_step=step, changed=changes, revision=self.revision)
                if self.baseline_group and len(changes) == 1:
                    review = observation.get("python_review", {}).get(changes[0], {})
                    line = review.get("start")
                    if type(line) is int and line > 0 and not review.get("truncated"):
                        self.rounds[-1]["edit_site"] = dict(path=changes[0], line=line)
                issues = self.review_issues.get(changes[0], ())
                bounds = observation.get("python_review", {}).get(changes[0], {})
                if self._repair_review(changes, action, bounds):
                    return
                if (self.features["repair_names"] and self.features["static_review"]
                        and len(self.rounds) == 1 and len(changes) == len(self.review_issues) == 1
                        and not self.review_deferred and self.review_attempt is None and self.test_args
                        and self.rounds[-1]["execution_confirmed"] and self._location_allowed(changes[0])
                        and tool in {"edit_lines", "replace_text"} and tool in self.enabled_specs
                        and not bounds.get("truncated", True)
                        and any(x.get("kind") in {"unbound_attribute_root", "unbound_runtime_name"}
                                and bounds["start"] <= x["line"] <= bounds["end"] + bounds["delta"] for x in issues)):
                    self.review_kind = "repair_names"
                    self._repair_roots = sorted(set(re.findall(r"\b([A-Za-z_]\w{0,31})\.\w+", action.args["new"])))[:12]
                    self._transition("review", "repair_names")
                else:
                    self._transition("retest", "repair_written")
            elif self.phase != "review":
                self.edits += 1
                if self.correcting:
                    self.correcting = False
                    if (self.features["bare_names"] and self.runtime_review is None
                            and any(x.get("kind") == "unbound_runtime_name"
                                    for p in changes for x in self.review_issues.get(p, ()))
                            and min(budget.remaining_actions, budget.remaining_steps) >= 4
                            and budget.remaining_seconds >= self._time_reserve(budget) + self.model_timeout):
                        self.runtime_review = dict(step=step, prior=self.review_attempt)
                        self.review_attempt = None
                        self.review_deferred = False
                        self.review_kind = "runtime_name"
                    if not self._pair_correction(changes, budget):
                        self._transition("verify", "variant_edit")
                elif self.edits >= self.edit_limit:
                    self._transition("verify", "edit_batch_limit")
        if self.phase == "review" and self.review_attempt is not None:
            self.review_attempt.update(changed=changes, remaining=dict(self.review_issues))
            if self.review_kind in REPAIR_REVIEWS and changes:
                self.rounds[-1].update(review_step=step, revision=self.revision)
            self._transition("verify", "review_finished")
        if tool == "run_visible_tests":
            self._observe_test(action, observation, step, budget)

    @staticmethod
    def _test_outcome(observation):
        result = observation.get("result") or {}
        if (not observation.get("ok") or observation.get("fatal") or result.get("timed_out") or
                result.get("collected") == 0 or result.get("status") not in {"passed", "failed"} or
                result.get("returncode") not in (0, 1) or result.get("errors") or
                not result.get("junit_case_records") or not (result.get("passed", 0) + result.get("failed", 0))):
            return "invalid"
        if result.get("failed") and result["returncode"] == 1 and result["status"] == "failed":
            return "failed"
        if result.get("status") == "passed" and result["returncode"] == 0:
            return "passed"
        return "invalid"

    @staticmethod
    def _normalized_test_target(target):
        path, separator, selector = target.partition("::")
        return PurePosixPath(path.replace("\\", "/")).as_posix() + separator + selector

    def _available_visible_tests(self):
        targets = self.visible_test_targets
        if not 1 <= len(targets) <= MAX_FALLBACK_TARGETS:
            return ()
        try:
            if all(self.is_readable_file(target.partition("::")[0]) for target in targets):
                return targets
        except (OSError, ValueError):
            return ()
        return ()

    def _prioritized_targets(self):
        if self.prioritize_visible_tests and self.first_test_step is None:
            return self._available_visible_tests()
        return ()

    def _fallback_trigger(self, requested, observation):
        if observation.get("error_code") == "target_missing":
            if len(requested) == 1 and requested <= GENERIC_TEST_DIRS:
                return "missing_generic_target"
            files = [target.partition("::")[0] for target in requested]
            if (len(files) > 1 and all(RELATIVE_TEST_PATH.fullmatch(path) and self.is_readable_path(path)
                                       for path in files)):
                return "missing_multiple_targets"
            return None
        result = observation.get("result") or {}
        if result.get("timed_out"):
            return "timeout"
        if result.get("status") == "no_tests":
            return "no_tests"
        if result.get("status") == "error" and result.get("returncode") == 2:
            return "collection_error"
        return None

    def _schedule_target_correction(self, action, observation, step, budget, outcome):
        if self.target_correction is not None or self.prioritized_test_step is not None:
            return False
        paths = action.args.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths):
            return False
        correction = observation.get("target_correction") if observation.get("error_code") == "target_missing" else None
        trigger = None
        if not correction:
            # A configured narrower node is allowed after a broader file or directory failed.
            requested = {self._normalized_test_target(path) for path in paths}
            trigger = ("configured_probe_after_pass" if outcome == "passed"
                       else self._fallback_trigger(requested, observation))
            targets = self._available_visible_tests() if trigger else ()
            # In a rejected multi-target invocation nothing ran, including any configured node.
            if not targets or (trigger != "missing_multiple_targets" and requested.intersection(targets)):
                return False
            correction = {"paths": targets, "timeout_seconds": budget.test_timeout}
        self.target_correction = {
            "requested_paths": list(paths),
            "corrected_paths": list(correction["paths"]),
            "effective_timeout": correction["timeout_seconds"],
            "step": step,
            "attempt_step": None,
        }
        if trigger is not None:
            self.target_correction["trigger"] = trigger
        return True

    def _location_allowed(self, path):
        return self._is_source(path) and self.is_readable_file(path) and self.is_editable_path(path)

    def _start_round(self, result, step, locations, confirmed, reason="visible_test_failed"):
        self.started_repair = time.monotonic()
        self.failed_test_cases = result.get("failure_cases", ())
        warning = warning_assertion(result) if confirmed and self.features["warning_guard"] else None
        if warning and not warning["warnings"]:
            warning = None
        failures = residual(result) if self.probe and confirmed and self.features["partial_repair"] else None
        partial = (progress(self.baseline_failures, failures)
                   if self.baseline and self.baseline["target"] == self.test_args else None)
        trace = (exception_trace(result, self.behavior_target)
                 if partial and (self.features["trace_reads"] or self.features["partial_guard"]) else None)
        frame = None
        if trace and self.features["trace_reads"]:
            frame = next((f for f in reversed(trace["frames"]) if self._location_allowed(f["path"])), None)
        self.rounds.append(dict(failure_step=step, signature=signature(result), candidates=locations,
                                locations=[hit for hit in locations if not hit.get("stale")],
                                reason=reason, evidence=public_evidence(result), failure_revision=self.revision,
                                warning=warning, failures=failures, partial=partial, trace=trace, trace_frame=frame,
                                inspections=self.repair_inspections, target=self.test_args,
                                execution_confirmed=confirmed))
        if self.baseline_group and confirmed:
            self.rounds[-1]["group"] = parameter_group(result)
        if (self.features["type_repair"] and confirmed and not self.probe and len(self.rounds) == 1
                and "read_lines" in self.enabled_specs):
            site = type_boundary(result, self.test_args, self.edited_sources, self._location_allowed)
            if site:
                self.rounds[-1]["type_boundary"] = site
        if self.features["repair_evidence"] and confirmed and partial:
            receiver = changed_receiver(self.consumer, partial, trace, failures)
            if receiver:
                self.rounds[-1]["remaining_receiver"] = receiver
        self._transition("repair", reason)

    def _read_emitter(self, hit):
        self.pending_read = Action("read_lines", {"path": hit["path"], "start": max(1, hit["line"]-15),
                                                 "end": hit["line"]+15}, "重定位")

    def _focus_warning(self, budget):
        """Spend the first source inspection on a previously read, unedited emitter."""
        repair = self.rounds[-1]
        if (not repair["warning"] or repair["warning"] != self.baseline_warning
                or not self.baseline or self.baseline["target"] != self.test_args
                or not self.baseline["evidence"] or self.baseline["evidence"] != repair["evidence"]
                or not self._repair_can_inspect(budget, 0)):
            return
        hits = self.memory.rank(repair["signature"], self.edited_sources, self._location_allowed,
                                include_hints=False)
        emitters = [hit for hit in hits if hit["emit_line"] and not hit["recently_edited"]]
        if emitters:
            repair.update(candidates=hits, locations=hits, focused_emitter=emitters[0])
            self._read_emitter(emitters[0])
            pair = self.warning_pair
            if (self.features["paired_warning"] and pair and pair["producer"] in self.edited_sources
                    and pair["path"] == emitters[0]["path"] and pair["warning_line"] == emitters[0]["line"]
                    and self._location_allowed(pair["producer"])):
                repair["paired_lookup"] = pair
                self.pending_read.args["start"] = max(1, pair["line"]-32)

    def _repeat(self, result, step, budget):
        previous = self.rounds[-1]
        current = signature(result)
        same_run = (previous["actual"] == self.test_args and previous["execution_confirmed"]
                    and previous["retest_confirmed"] and previous["failure_revision"] < self.revision)
        matched = bool(same_run and current and previous["signature"] == current)
        recovered = bool(same_run and self.features["restored_failure"] and self.baseline
                         and self.baseline["target"] == self.test_args and previous["failure_revision"] > 0
                         and restored(self.baseline["evidence"], previous["evidence"], public_evidence(result)))
        site = previous.get("edit_site")
        group = bool(same_run and self.baseline_group and self.baseline["target"] == self.test_args
                     and previous["failure_revision"] > 0 and site and "read_lines" in self.enabled_specs
                     and self._location_allowed(site["path"])
                     and restored(self.baseline_group, previous.get("group"), parameter_group(result)))
        missing = bool(same_run and self.features["warning_guard"]
                       and self.baseline_warning == previous["warning"]
                       and self.baseline and self.baseline["target"] == self.test_args
                       and lost_warning(previous["warning"], warning_assertion(result)))
        failed_call = None
        if (same_run and len(self.rounds) == 1 and self.features["warning_exception"]
                and self.features["warning_guard"] and self.baseline_warning == previous["warning"]
                and self.baseline and self.baseline["target"] == self.test_args
                and previous["failure_revision"] > 0 and "read_lines" in self.enabled_specs):
            failed_call = warning_call(previous["warning"], result, self.qualified_calls.values(),
                                       self._location_allowed)
        remaining = residual(result) if same_run and previous["failures"] else None
        partial = bool(progress(previous["failures"], remaining) or
                       (previous["partial"] and repeated_residual(previous["failures"], remaining)))
        new_frame = None
        if (same_run and previous["partial"] and self.features["partial_guard"]
                and self.features["trace_reads"] and previous["trace"]):
            new_frame = changed_exception(previous["trace"], exception_trace(result, self.behavior_target),
                                          previous.get("changed", ()))
            if new_frame and not self._location_allowed(new_frame["path"]):
                new_frame = None
        previous.update(matched=matched, restored_failure=recovered, restored_group=group, warning_lost=missing,
                        residual_retry=partial, new_exception_frame=new_frame, retest_signature=current)
        repeated_type = None
        first = previous.get("type_boundary")
        if (first and same_run and self.features["type_repair"] and len(self.rounds) == 1
                and first["path"] in previous.get("changed", ()) and "read_lines" in self.enabled_specs):
            latest = type_boundary(result, self.test_args, self.edited_sources, self._location_allowed)
            if latest and dict(first, line=latest["line"]) == latest:
                repeated_type = latest
        retry = matched or recovered or group or missing or partial or new_frame or failed_call or repeated_type
        if (self.iterative and same_run and self.probe and previous.get("changed") and
                previous["failures"] and remaining and previous["failures"]["cases"] == remaining["cases"]):
            retry = True
        if not retry or len(self.rounds) >= self.round_limit:
            previous["stop"] = "round_limit" if len(self.rounds) >= self.round_limit else "unmatched_or_incomplete_evidence"
            return False
        previous["remaining"] = dict(actions=budget.remaining_actions, steps=budget.remaining_steps,
                                     seconds=budget.remaining_seconds, edit_estimate=self.last_request_estimate)
        if min(budget.remaining_actions, budget.remaining_steps) < 3:
            self.stop_reason = "第二轮需要重定位、修改、复测三个动作和步骤。"
        elif budget.remaining_seconds < self.test_args["timeout_seconds"] + self.model_timeout:
            self.stop_reason = "第二轮时间不足。"
        elif self.check_reserve:
            try:
                self.check_reserve(self.last_request_estimate)
            except PolicyBudgetExceeded as exc:
                self.stop_reason = f"第二轮额度不足：{exc}"
        if self.stop_reason:
            previous["stop"] = self.stop_reason
            return False
        evidence = previous["signature"] if missing else current
        locations = self.memory.rank(evidence, self.edited_sources, self._location_allowed,
                                     self.features["refresh_locations"], refresh_changed=recovered)
        self.repair_inspections = dict.fromkeys(REPAIR_INSPECTION_LIMITS, 0)
        self._start_round(result, step, locations, previous["retest_confirmed"],
                          "repeat_type_error" if repeated_type else
                          "warning_exception" if failed_call else
                          "partial_exception" if new_frame else "warning_lost" if missing else
                          "restored_group" if group else "partial_progress" if partial else
                          "restored_failure" if recovered else "repeat_diagnostic")
        if repeated_type:
            self.rounds[-1]["type_boundary"] = repeated_type
            self.pending_read = Action("read_lines", dict(path=repeated_type["path"],
                                       start=max(1, repeated_type["line"]-30), end=repeated_type["line"]+10),
                                       "核对类型错误的调用位置")
            return True
        if failed_call:
            self.rounds[-1].update(failed_call=failed_call)
            line = failed_call["line"]
            self.pending_read = Action("read_lines", dict(path=failed_call["path"],
                                       start=max(1, line-45), end=line+15), "核实新增调用")
            return True
        if group:
            self.pending_read = Action("read_lines", dict(path=site["path"], start=max(1, site["line"]-40),
                                                         end=site["line"]+20), "复核共同分支")
            return True
        if new_frame:
            self.rounds[-1].update(trace_frame=new_frame, partial=previous["partial"],
                                   trace=exception_trace(result, self.behavior_target))
            self.pending_read = Action("read_lines", dict(path=new_frame["path"], start=max(1,new_frame["line"]-20),
                                                         end=new_frame["line"]+20), "重定位")
            return True
        if missing:
            self.rounds[-1].update(warning=previous["warning"], signature=evidence)
        if locations:
            self._read_emitter(locations[0])
        return True

    def _probe_result(self, actual, confirmed, result, outcome):
        """Only report red-to-green on the same executed, complete case set."""
        regression = self.phase == "regression"
        paths = list(self.regression_targets) if regression else [self.behavior_target]
        count = result.get("junit_case_records")
        valid = (confirmed and actual["paths"] == paths and count and result.get("case_set_sha256")
                 and not result.get("skipped") and count == result.get("collected")
                 and count == result.get("passed", 0) + result.get("failed", 0))
        if not valid:
            return "invalid"
        if regression:
            return outcome
        identity = dict(target=actual, cases=result["case_set_sha256"])
        if self.phase == "locate":
            self.probe.update(baseline=identity, reproduced=outcome == "failed")
        elif self.probe["baseline"] and identity != self.probe["baseline"]:
            return "invalid"
        elif outcome == "passed":
            self.probe["fixed"] = self.probe["reproduced"]
        return outcome

    def _pair_correction(self, changes, budget):
        if (not self.features["edit_context"] or not self._challenge_review() or self.review_attempt
                or self.review_issues or min(budget.remaining_steps, budget.remaining_actions) < 4
                or budget.remaining_seconds < self._time_reserve(budget) + self.model_timeout
                or not {"replace_text", "edit_lines"} & self.enabled_specs.keys()):
            return False
        path = self.edit_context.other_risk(self.consumer, changes)
        if not path or not self._location_allowed(path):
            return False
        self.review_kind = "paired"
        self.review_issues[path] = [dict(kind="related_counterexample")]
        self._transition("review", "paired_variant_risk")
        return True

    def _variant_readable(self):
        path = self.variant_target.partition("::")[0]
        return self.is_readable_file(path) and not self.is_editable_path(path)

    def _observe_variant(self, result, step, budget, outcome, actual, confirmed):
        count = result.get("junit_case_records")
        cases = result.get("case_set_sha256")
        if (not confirmed or actual["paths"] != [self.variant_target] or not count or not cases
                or result.get("skipped") or result.get("collected") != count
                or count != result.get("passed", 0) + result.get("failed", 0)
                or actual["timeout_seconds"] != budget.test_timeout
                or (self.variants and cases != self.variants[0]["cases"])):
            outcome = "invalid"
        self.variants.append(dict(step=step, revision=self.revision, outcome=outcome, target=actual,
                                  cases=cases, passed=result.get("passed"), failed=result.get("failed")))
        if self.iterative and outcome == "failed" and self._variant_readable():
            last = self.variants[-1]
            last.update(inspections=0, inspection_limit=3)
            extra = result.get("first_exception") or {}
            if not extra:
                for case in result.get("failure_cases") or []:
                    diag = case.get("diagnostic") or {}
                    if diag.get("complete") and diag.get("exception"):
                        extra = dict(name=case.get("name"), exception=diag["exception"])
                        break
            error = re.match(r"^(\w{1,64}(?:Error|Exception)): ", extra.get("exception") or "")
            name = extra.get("name") or ""
            if error and re.fullmatch(r"[\w.\[\]/:-]{1,180}", name):
                last.update(exception=error[1], error_case=name)
            if len(self.variants) > 1:
                prev = self.variants[-2]
                last.update(delta=last["passed"]-prev["passed"],
                            same_case=bool(last.get("error_case") and last["error_case"]==prev.get("error_case")))
                last["inspection_limit"] = 1 if last["delta"] <= 0 else 2
                if last["passed"] > max(v["passed"] for v in self.variants[:-1]):
                    self.checkpoint_test = None
        # Observation labels are data only. Do not copy tracebacks or generated code.
        if outcome == "failed" and self.features["variant_feedback"]:
            self.variant_brief = ""
            if (self.features["counterexample_read"] and self._variant_readable()
                    and (self.features["early_feedback"] or self._challenge_review())):
                self.variant_brief = failure_brief(result, self._location_allowed)
            self.variants[-1]["examples"] = [
                name[-100:] for case in (result.get("failure_cases") or [])[:6]
                if isinstance(case, dict) and isinstance((name := case.get("name")), str)
                and re.fullmatch(r"[a-zA-Z0-9._:\[\]/-]{1,250}", name)]
        timed = self._timed_challenge()
        floor = self._correction_floor(budget) if timed else 4 * budget.test_timeout + self.model_timeout
        left = min(budget.remaining_steps, budget.remaining_actions)
        if timed or self.iterative:
            self.variants[-1].update(seconds_left=round(budget.remaining_seconds, 2),
                                     actions_left=budget.remaining_actions, steps_left=budget.remaining_steps,
                                     correction_floor=floor)
        if (outcome == "failed" and len(self.variants) < self.variant_limit and self._variant_readable()
                and self.read_sources and self.test_args
                and left >= (5 if self.reserve_variants else VERIFY_ACTIONS + 1)
                and budget.remaining_seconds >= floor):
            self.correcting = True
            self._transition("edit", "variant_counterexample")
        else:
            self._transition("regression", "variants_finished")

    def _passed(self):
        if (self.variant_target and self.probe["fixed"] and len(self.variants) < self.variant_limit
                and (not self.variants or self.variants[-1]["revision"] != self.revision)):
            self.verification_status = "pending_regression"
            self._transition("variants", "behavior_passed")
        elif self.regression_targets:
            self.verification_status = "pending_regression"
            self._transition("regression", "behavior_passed")
        else:
            if self.probe and not self.probe["fixed"]:
                self.verification_status = "unconfirmed"
            self._transition("done", "visible_test_passed")

    def _observe_test(self, action, observation, step, budget):
        outcome = self._test_outcome(observation)
        result = observation.get("result") or {}
        command = result.get("command", [])
        index = next((index for index, item in enumerate(command) if item.startswith("--junitxml=")), None)
        actual = dict(paths=command[index+1:] if index is not None else action.args.get("paths", []),
                      timeout_seconds=result.get("timeout_seconds", budget.test_timeout))
        confirmed = index is not None and bool(actual["paths"]) and "timeout_seconds" in result
        if self.checkpoint_test and self.checkpoint_test["step"] == step:
            count = result.get("junit_case_records")
            valid = (confirmed and actual["paths"] == list(self.regression_targets)
                     and actual["timeout_seconds"] == budget.test_timeout and count
                     and result.get("case_set_sha256") and not result.get("skipped")
                     and count == result.get("collected") == result.get("passed", 0) + result.get("failed", 0))
            self.checkpoint_test["outcome"] = outcome if valid else "invalid"
            return
        if self.phase == "variants":
            self._observe_variant(result, step, budget, outcome, actual, confirmed)
            return
        if self.probe:
            outcome = self._probe_result(actual, confirmed, result, outcome)
        category = outcome
        if outcome == "invalid":
            category = (observation.get("error_code") or
                        {"skipped": "partial", "timeout": "timeout", "error": "execution_error",
                         "no_tests": "no_tests"}.get(result.get("status"), "invalid"))
        self.test_history.append(dict(step=step, revision=self.revision, target=actual, confirmed=confirmed,
                                      outcome=category, passed=result.get("passed"), skipped=result.get("skipped")))
        if self.phase == "regression":
            self.probe["regression"] = outcome
            self.verification_status = outcome
            if outcome == "passed" and not self.probe["fixed"]:
                self.verification_status = "unconfirmed"
            elif outcome == "passed" and self.variant_target and self.features["variant_feedback"]:
                last = self.variants[-1] if self.variants else {}
                if last.get("revision") != self.revision or last.get("outcome") != "passed":
                    self.verification_status = "failed" if last.get("outcome") == "failed" else "incomplete"
            if outcome == "invalid":
                self.stop_reason = "公开回归测试未完整执行。"
            else:
                self._transition("done", "regression_finished")
            return
        if self.phase == "locate":
            self.precheck_step, self.precheck_outcome = step, outcome
            if (self.revision == 0 and confirmed and outcome == "failed"
                    and actual["paths"] == list(self._available_visible_tests()) and len(actual["paths"]) == 1):
                self.baseline = dict(target=actual, evidence=public_evidence(result))
                if self.probe and self.features["group_repair"]:
                    self.baseline_group = parameter_group(result)
                if self.probe and self.features["consumer_review"]:
                    self.consumer = consumer_review(result, self.behavior_target, self._location_allowed,
                                                    caller_hint=self.features["caller_hint"])
                if self.features["warning_guard"]:
                    self.baseline_warning = warning_assertion(result)
                if self.probe and self.features["partial_repair"]:
                    self.baseline_failures = residual(result)
        elif self.phase == "retest":
            self.retest_step, self.verification_status = self.retest_step or step, outcome
            self.rounds[-1].update(retest_step=step, outcome=outcome, actual=actual, retest_confirmed=confirmed,
                                   elapsed_seconds=time.monotonic()-self.started_repair)
            if outcome == "failed" and self._repeat(result, step, budget):
                return
            if outcome == "invalid":
                self.stop_reason = "同一目标的复测未有效执行。"
            elif outcome == "passed" and self.probe:
                self._passed()
            elif not self.stop_reason:
                self._transition("done", "retest_finished")
            return
        else:
            if not self.variants:
                self.first_test_step = step
                self.first_test_paths = action.args.get("paths", [])
                self.first_test_outcome = outcome
            self.verification_status = outcome
        if (self.phase == "verify" and outcome != "failed"
                and self._schedule_target_correction(action, observation, step, budget, outcome)):
            self.verification_status = "pending_target_check"
            return
        if outcome != "invalid":
            self.test_args = actual
        if self.phase == "verify":
            if outcome == "failed" and self.variants:
                self._transition("done", "primary_regressed")
            elif outcome == "failed":
                self._start_round(result, step, [], confirmed)
                self._focus_warning(budget)
            elif outcome == "passed":
                self._passed()
            else:
                self.stop_reason = "改后可见测试未有效执行。"

    def summary(self):
        failures = [dict(t) for t in self.request_failures]
        if failures and failures[-1]["outcome"] == "scheduled" and self.steps_used >= self.recovery_step:
            # A fresh phase/budget check may have preempted the reserved step.
            failures[-1]["outcome"] = "withheld"
        rounds = []
        for repair in self.rounds:
            decisions = [item for item in self.decisions
                         if repair["failure_step"] < item["step"] <= repair.get("retest_step", self.steps_used)]
            rounds.append(dict(repair, model_seconds=sum(item["wait_seconds"] for item in decisions),
                               tool_seconds=sum(item.get("tool_ms", 0) for item in decisions) / 1000,
                               withheld_steps=[item["step"] for item in decisions if not item["dispatched"]]))
        return {
            "name": "phased",
            "version": 27,
            "iterative_repair": self.iterative,
            "round_limit": self.round_limit,
            "checkpoint_history": self.checkpoint_history,
            "extended_limits": self.extended,
            "challenge_timing": self.timing,
            "request_timeout_seconds": self.model_timeout,
            "runtime_review": self.runtime_review,
            "expanded_at": self.expanded_at,
            "reserve_step": self.reserve_step,
            "variant_limit": self.variant_limit if self.variant_target else 0,
            "recall": self.recalled,
            "focused_searches": self.searches,
            "variants": self.variants,
            "revision": "v27",
            "split_edits": self.split_history,
            "counterexample_read": self.variant_read_step,
            "checkpoint_test": self.checkpoint_test,
            "edit_context": self.edit_context.shown,
            "return_check": self.return_check,
            "registry_check": self.registry_check,
            "dispatch_history": self.dispatch_history,
            "index_trace": self.index_trace,
            "review_kind": self.review_kind,
            "iteration_review": self.iteration_review,
            "warning_pair": self.warning_pair,
            "qualified_calls": list(self.qualified_calls.values()),
            "consumer_checks": self.consumer_checks,
            "dispatch_checks": self.dispatch_checks,
            "blocked_edits": self.blocked_edits,
            "features": self.features,
            "request_failures": failures,
            "timeouts": [f for f in failures if f["reason"] == "timeout"],
            "review": dict(attempt=self.review_attempt, pending=self.review_issues, deferred=self.review_deferred),
            "decisions": self.decisions,
            "stop_reason": self.stop_reason,
            "phase": self.phase,
            "decision_steps": self.steps_used,
            "location_actions": self.location_actions,
            "focused_reads": self.focused_reads,
            "limits": {"focused_reads": self.read_limit, "edit_batch": self.edit_limit,
                       "location_actions": self.locate_actions, "location_tokens": self.locate_tokens,
                       "verification_actions": VERIFY_ACTIONS, "verification_steps": VERIFY_STEPS,
                       "verification_token_floor": VERIFY_TOKENS},
            "first_edit_step": self.first_edit_step,
            "source_revision": self.revision,
            "transitions": self.transitions,
            "verification": {
                "behavior": self.probe,
                "baseline_group": self.baseline_group,
                "consumer": self.consumer,
                "baseline": self.baseline,
                "tests": self.test_history,
                "status": self.verification_status,
                "paths": [] if self.test_args is None else self.test_args["paths"],
                "precheck_step": self.precheck_step,
                "precheck_outcome": self.precheck_outcome,
                "first_step": self.first_test_step,
                "prioritized_test_step": self.prioritized_test_step,
                "first_outcome": self.first_test_outcome,
                "first_paths": self.first_test_paths,
                "repair_step": self.repair_step,
                "rounds": rounds,
                "repair_inspections": dict(self.rounds[0]["inspections"] if self.rounds else self.repair_inspections),
                "retest_step": self.retest_step,
                "target_correction": self.target_correction,
            },
        }
