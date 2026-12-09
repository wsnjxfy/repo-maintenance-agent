"""Opt-in phase control for the repository maintenance workflow."""

from pathlib import PurePosixPath
import re

from .agent import Action, WorkflowBudgetReserved


EDIT_TOOLS = {"apply_patch", "replace_text", "create_file", "edit_lines", "revert_file"}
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
TEST_FILE_PATTERN = r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.py"
PUBLIC_TEST_FILE = re.compile(TEST_FILE_PATTERN)
PUBLIC_TEST_NODE = re.compile(
    TEST_FILE_PATTERN + r"(?:::[A-Za-z_]\w*)*::test_?\w*(?:\[[A-Za-z0-9_. /:-]+\])?"
)
REPAIR_TEST_TOOLS = {"read_lines", "search_text", "search_regex", "find_symbol"}
REPAIR_INSPECTION_LIMITS = {"test": 2, "source": 1, "diff": 1}


def validate_phased_tools(names):
    required = {"read_lines", "run_visible_tests", "finish"}
    enabled = set(names)
    if not required <= enabled or not EDIT_TOOLS & enabled:
        raise ValueError("phased workflow requires read_lines, run_visible_tests, finish and an editing tool")


class PhasedWorkflow:
    def __init__(self, is_editable_path, max_total_tokens, model_timeout, *,
                 is_readable_file, visible_test_targets=(), can_show_diff=True):
        self.is_editable_path = is_editable_path
        self.is_readable_file = is_readable_file
        self.max_total_tokens = max_total_tokens
        self.model_timeout = model_timeout
        self.can_show_diff = can_show_diff
        self.visible_test_targets = tuple(dict.fromkeys(
            target for target in visible_test_targets
            if isinstance(target, str) and PUBLIC_TEST_NODE.fullmatch(target)))
        self.phase = "locate"
        self.transitions = []
        self.candidates = set()
        self.read_sources = set()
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

    def _transition(self, phase, reason):
        self.transitions.append({"step": self.steps_used, "phase": phase, "reason": reason})
        self.phase = phase

    def _focus(self, reason):
        self.focused = True
        self._transition("locate", reason)
        if not self.candidates:
            self.stop_reason = "定位达到限额，尚无可定向读取的源码位置。"

    def redirect(self, destination):
        """Handle a request withheld by a stage reservation."""
        if destination == "locate":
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
        timeout = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
        extra = budget.test_timeout if self.visible_test_targets and self.target_correction is None else 0
        return 2 * timeout + self.model_timeout + extra

    def guard_request(self, budget, used, estimate):
        """Use the adapter's estimate, including its current retry output cap."""
        self.last_request_estimate = estimate
        if self.phase == "locate" and not self.focused and used + estimate > LOCATE_TOKENS:
            raise WorkflowBudgetReserved("locate")
        if self.phase in {"locate", "edit"}:
            reserve = max(VERIFY_TOKENS, 2 * estimate)
            if (self.max_total_tokens is not None and
                    used + estimate + reserve > self.max_total_tokens):
                raise WorkflowBudgetReserved("verify")
            if budget.remaining_seconds < self._time_reserve(budget) + self.model_timeout:
                raise WorkflowBudgetReserved("verify")
        else:
            if (self.phase == "verify" and self.max_total_tokens is not None and
                    used + 2 * estimate > self.max_total_tokens):
                raise WorkflowBudgetReserved("repair_budget")
            test_time = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
            if budget.remaining_seconds < test_time + self.model_timeout:
                raise WorkflowBudgetReserved("time")

    def before_step(self, step, budget, used):
        if self.stop_reason:
            return None
        self.steps_used = step
        if self.phase == "done":
            return Action("finish", {"reason": "已执行改后可见测试并记录结果。"}, "提交结果")
        if self.phase == "repair" and min(budget.remaining_steps, budget.remaining_actions) < 2:
            self.stop_reason = "剩余额度不足以完成修正和同一目标复测。"
            return None
        if self.phase == "locate" and not self.focused:
            if self.location_actions >= LOCATE_ACTIONS or used >= LOCATE_TOKENS:
                self._focus("location_limit")
        if self.phase in {"locate", "edit"} and not self.stop_reason:
            if (budget.remaining_actions <= VERIFY_ACTIONS or budget.remaining_steps <= VERIFY_STEPS or
                    budget.remaining_seconds <= self._time_reserve(budget)):
                self.redirect("verify")
        pending = (self.target_correction if self.phase == "verify" and self.target_correction
                   and self.target_correction["attempt_step"] is None else None)
        test_args = self.test_args
        if pending:
            test_args = {"paths": pending["corrected_paths"], "timeout_seconds": pending["effective_timeout"]}
        if self.phase in {"verify", "retest"} and test_args and not self.stop_reason:
            if budget.remaining_actions < 1 or budget.remaining_seconds < test_args["timeout_seconds"]:
                self.stop_reason = "剩余动作或时间不足以按原参数执行可见验证。"
                return None
            if pending:
                pending["attempt_step"] = step
            args = {"paths": list(test_args["paths"]), "timeout_seconds": test_args["timeout_seconds"]}
            return Action("run_visible_tests", args, "验证")
        return None

    def guidance(self, budget, used):
        remaining = f"剩余 {budget.remaining_actions} 个动作、{budget.remaining_steps} 个步骤。"
        if self.phase == "locate" and not self.focused:
            detail = ("用题面定位具体源码。读到证据后用 note 记录位置、行为和验证思路，再编辑。"
                      "可选择一次最小公开测试作改前对照。")
        elif self.phase in {"locate", "edit"}:
            detail = self._focused_next()
        elif self.phase == "verify":
            detail = "下一动作选择 run_visible_tests，指定现有公开测试目标。"
            if self.visible_test_targets:
                targets = "、".join(self.visible_test_targets[:MAX_FALLBACK_TARGETS])
                detail += f"优先使用任务已配置的小目标：{targets}。"
        else:
            detail = self._repair_next(budget, used)
        return f"控制阶段 {self.phase}。{remaining}{detail}"

    def _focused_next(self):
        options = []
        if self.read_sources:
            paths = "、".join(sorted(self.read_sources)[:3])
            options.append(f"现在可以用编辑工具修改已读源码 {paths}。")
        remaining_reads = FOCUSED_READS - self.focused_reads
        if remaining_reads and self.candidates:
            paths = "、".join(sorted(self.candidates)[:6])
            options.append(f"还可对 {paths} 执行 {remaining_reads} 次 read_lines，指定未读过的起止行。")
        if self.revision:
            options.append("已有源码修改，可以选择 run_visible_tests，或请求移交验证。")
        return "".join(options) or "尚无可编辑的已读证据，可以用 finish 结束本次尝试。"

    def _repair_can_inspect(self, budget, used):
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
        if self._known_read(action):
            return "source"
        return None

    def _repair_next(self, budget, used):
        detail = "根据可见失败定向修改源码。成功修改后，控制器按原目标和时限复测。"
        if not self._repair_can_inspect(budget, used):
            return detail
        remaining = {name: limit - self.repair_inspections[name]
                     for name, limit in REPAIR_INSPECTION_LIMITS.items()}
        files = self._repair_test_files()
        if remaining["test"] and files:
            paths = "、".join(files[:3])
            detail += f"还可对失败测试目标 {paths} 定向查看 {remaining['test']} 次，例如指定该路径和行号的 read_lines。"
        if remaining["source"] and self.read_sources:
            paths = "、".join(sorted(self.read_sources)[:3])
            detail += f"还可对已读源码 {paths} 补读一次。"
        if remaining["diff"] and self.can_show_diff:
            detail += "还可用 show_diff 查看一次当前补丁。"
        return detail

    def reject(self, action, history, history_limit, budget, used):
        """Return a reason if the proposed action must not be dispatched."""
        tool = action.tool
        if tool == "read_lines":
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
                return None
            inspection = self._repair_inspection(action)
            if (inspection is not None
                    and self.repair_inspections[inspection] < REPAIR_INSPECTION_LIMITS[inspection]
                    and self._repair_can_inspect(budget, used)):
                return None
            return "当前修正阶段不能执行此操作。" + self._repair_next(budget, used)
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
                self._transition("verify", "test_requested")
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
            if self.phase == "locate":
                self._transition("edit", "source_edit_requested")
            return None
        if self.focused or self.phase == "edit":
            if self._known_read(action) and self.focused_reads < FOCUSED_READS:
                return None
            if tool == "show_diff" and self.phase == "edit":
                return None
            return "定位额度已收紧。" + self._focused_next()
        return None

    @staticmethod
    def _read_key(args):
        return args.get("path"), args.get("start", 1), args.get("end")

    def _known_read(self, action):
        path = action.args.get("path")
        return action.tool == "read_lines" and isinstance(path, str) and path in self.candidates

    def observe(self, action, observation, step, budget):
        tool = action.tool
        if self.phase == "locate" and tool != "finish":
            self.location_actions += 1
        if self.phase == "repair":
            inspection = self._repair_inspection(action)
            if inspection is not None:
                self.repair_inspections[inspection] += 1
        elif tool == "read_lines" and (self.focused or self.phase == "edit"):
            self.focused_reads += 1
        result = observation.get("result") or {}
        if observation.get("ok") and tool in LOCATE_TOOLS:
            paths = {match.get("path") for key in ("matches", "definitions") for match in result.get(key, [])}
            if tool == "map_repository":
                paths.update(path for path, symbols in result["files"].items() if isinstance(symbols, list) and symbols)
            if tool == "read_lines" and result.get("lines"):
                paths.add(result["path"])
                if self.is_editable_path(result["path"]):
                    self.read_sources.add(result["path"])
            self.candidates.update(path for path in paths - self.candidates
                                   if isinstance(path, str) and self.is_editable_path(path))
        if tool in EDIT_TOOLS and observation.get("ok") and observation.get("source_changes"):
            self.revision += 1
            self.candidates.update(observation["source_changes"])
            self.first_edit_step = self.first_edit_step or step
            if self.phase == "repair":
                self.repair_step = step
                self._transition("retest", "repair_written")
            else:
                self.edits += 1
                if self.edits >= EDIT_BATCH:
                    self._transition("verify", "edit_batch_limit")
        if tool == "run_visible_tests":
            self._observe_test(action, observation, step, budget)

    @staticmethod
    def _test_outcome(observation):
        result = observation.get("result") or {}
        if (not observation.get("ok") or result.get("timed_out") or
                result.get("returncode") not in (0, 1) or result.get("errors") or
                not result.get("junit_case_records") or not (result.get("passed", 0) + result.get("failed", 0))):
            return "invalid"
        if result.get("failed") and result["returncode"] == 1:
            return "failed"
        if result.get("status") == "passed" and result["returncode"] == 0:
            return "passed"
        return "invalid"

    @staticmethod
    def _normalized_test_target(target):
        path, separator, selector = target.partition("::")
        return PurePosixPath(path.replace("\\", "/")).as_posix() + separator + selector

    @staticmethod
    def _fallback_trigger(requested, observation):
        if observation.get("error_code") == "target_missing":
            if len(requested) == 1 and requested <= GENERIC_TEST_DIRS:
                return "missing_generic_target"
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
        if self.target_correction is not None:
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
            if (trigger is None or not 1 <= len(self.visible_test_targets) <= MAX_FALLBACK_TARGETS
                    or requested.intersection(self.visible_test_targets)):
                return False
            correction = {"paths": self.visible_test_targets, "timeout_seconds": budget.test_timeout}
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

    def _observe_test(self, action, observation, step, budget):
        outcome = self._test_outcome(observation)
        if self.phase == "locate":
            self.precheck_step, self.precheck_outcome = step, outcome
        elif self.phase == "retest":
            self.retest_step, self.verification_status = step, outcome
            if outcome == "invalid":
                self.stop_reason = "同一目标的复测未有效执行。"
            else:
                self._transition("done", "retest_finished")
            return
        else:
            self.first_test_step = step
            self.first_test_paths = action.args.get("paths", [])
            self.first_test_outcome = self.verification_status = outcome
        if (self.phase == "verify" and outcome != "failed"
                and self._schedule_target_correction(action, observation, step, budget, outcome)):
            self.verification_status = "pending_target_check"
            return
        if outcome != "invalid":
            result = observation["result"]
            self.test_args = {"paths": list(action.args["paths"]),
                              "timeout_seconds": result.get("timeout_seconds", budget.test_timeout)}
        if self.phase == "verify":
            if outcome == "failed":
                self._transition("repair", "visible_test_failed")
            elif outcome == "passed":
                self._transition("done", "visible_test_passed")
            else:
                self.stop_reason = "改后可见测试未有效执行。"

    def summary(self):
        return {
            "name": "phased",
            "version": 4,
            "phase": self.phase,
            "decision_steps": self.steps_used,
            "location_actions": self.location_actions,
            "focused_reads": self.focused_reads,
            "limits": {"location_actions": LOCATE_ACTIONS, "location_tokens": LOCATE_TOKENS,
                       "verification_actions": VERIFY_ACTIONS, "verification_steps": VERIFY_STEPS,
                       "verification_token_floor": VERIFY_TOKENS},
            "first_edit_step": self.first_edit_step,
            "source_revision": self.revision,
            "transitions": self.transitions,
            "verification": {
                "status": self.verification_status,
                "paths": [] if self.test_args is None else self.test_args["paths"],
                "precheck_step": self.precheck_step,
                "precheck_outcome": self.precheck_outcome,
                "first_step": self.first_test_step,
                "first_outcome": self.first_test_outcome,
                "first_paths": self.first_test_paths,
                "repair_step": self.repair_step,
                "repair_inspections": dict(self.repair_inspections),
                "retest_step": self.retest_step,
                "target_correction": self.target_correction,
            },
        }
