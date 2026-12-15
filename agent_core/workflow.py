"""Opt-in phase control for the repository maintenance workflow."""

from pathlib import PurePosixPath
import re
import time

from contracts.public_cases import changed_exception, exception_trace, lost_warning, warning_assertion
from .repair import (adds_missing_method, consumer_review, dispatch_query, frame_read, masking_edit,
                     paired_rules, progress, repeated_residual, residual)
from .diagnostics import SourceMemory, parameter_group, public_evidence, restored, signature
from .agent import Action, PolicyBudgetExceeded, WorkflowBudgetReserved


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
TEST_PATH_PATTERN = r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*"
RELATIVE_TEST_PATH = re.compile(TEST_PATH_PATTERN)
TEST_FILE_PATTERN = TEST_PATH_PATTERN + r"\.py"
PUBLIC_TEST_FILE = re.compile(TEST_FILE_PATTERN)
PUBLIC_TEST_NODE = re.compile(
    TEST_FILE_PATTERN + r"(?:::[A-Za-z_]\w*)*::test_?\w*(?:\[[A-Za-z0-9_. /:-]+\])?"
)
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
                 baseline_probe=False, behavior_target=None, regression_targets=(), features=None):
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
                             group_repair=True, consumer_review=True, patch_feedback=True)
        for key, value in (features or {}).items():
            if key not in self.features or type(value) is not bool:
                raise ValueError(f"Unknown phased feature or non-boolean flag: {key}")
            self.features[key] = value
        self.baseline_probe = baseline_probe
        self.baseline = None
        self.baseline_warning = None
        self.baseline_failures = None
        self.baseline_group = None
        self.consumer = None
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
            event.update(outcome="scheduled", recovery_step=self.recovery_step)
            if self.phase == "locate" and self.candidates and not self.focused:
                self._focus(reason + "_with_candidates")
            return True
        return self.verify_after_failure(budget)

    def verify_after_failure(self, budget):
        """No new model choice or replay of an already tested revision."""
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

    def _transition(self, phase, reason):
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
        if self.phase == "review":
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
        if self.phase == "locate" and not self.focused and used + estimate > LOCATE_TOKENS:
            raise WorkflowBudgetReserved("locate")
        if self.phase in {"locate", "edit"}:
            reserve = max(VERIFY_TOKENS, 2 * estimate)
            if (self.max_total_tokens is not None and
                    used + estimate + reserve > self.max_total_tokens):
                raise WorkflowBudgetReserved("verify")
            available = budget.remaining_seconds - self._time_reserve(budget)
            if available < self.model_timeout:
                raise WorkflowBudgetReserved("verify")
        else:
            if (self.phase == "verify" and self.max_total_tokens is not None and
                    used + 2 * estimate > self.max_total_tokens):
                raise WorkflowBudgetReserved("repair_budget")
            test_time = self.test_args["timeout_seconds"] if self.test_args else budget.test_timeout
            available = budget.remaining_seconds - test_time
            if available <= 0 or (self.phase == "verify" and available < self.model_timeout):
                raise WorkflowBudgetReserved("time")
        return min(available, self.model_timeout)

    def _inspect_consumer(self, step, budget, used):
        review = self.consumer
        if (not review or self.phase != "locate" or self.focused or self.revision
                or self.location_actions >= LOCATE_ACTIONS or used >= LOCATE_TOKENS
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
        if (query and "search_step" not in review and "search_regex" in self.enabled_specs
                and self.is_readable_path(query["path"])):
            review["search_step"] = step
            return Action("search_regex", dict(query), "核对同类分派规则")
        pair = review.get("pair")
        if (pair and "pair_step" not in review and "read_lines" in self.enabled_specs
                and pair["path"] not in self.read_sources and self._location_allowed(pair["path"])):
            review["pair_step"] = step
            return Action("read_lines", dict(pair), "核对两种类型的处理方式")
        return None

    def before_step(self, step, budget, used):
        if self.stop_reason:
            return None
        self.steps_used = step
        if (self.phase == "locate" and not self.revision and self.precheck_step is None
                and self.baseline_probe and (self.behavior_target or self.features["restored_failure"]) and step == 1
                and min(budget.remaining_actions, budget.remaining_steps) > VERIFY_ACTIONS + 2
                and budget.remaining_seconds >= budget.test_timeout + self._time_reserve(budget)):
            targets = self._prioritized_targets()
            if len(targets) == 1:
                return Action("run_visible_tests", dict(paths=list(targets), timeout_seconds=budget.test_timeout),
                              "公开基线")
        inspection = self._inspect_consumer(step, budget, used)
        if inspection:
            return inspection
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
            if self.location_actions >= LOCATE_ACTIONS or used >= LOCATE_TOKENS:
                self._focus("location_limit")
        if self.phase in {"locate", "edit"} and not self.stop_reason:
            if (budget.remaining_actions <= VERIFY_ACTIONS or budget.remaining_steps <= VERIFY_STEPS or
                    budget.remaining_seconds <= self._time_reserve(budget)):
                self.redirect("verify")
        if self.phase == "review":
            can_review = (min(budget.remaining_actions, budget.remaining_steps) >= 3 and
                          budget.remaining_seconds >= self._time_reserve(budget) and
                          (self.max_total_tokens is None or used + 2*self.last_request_estimate <= self.max_total_tokens))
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

    def guidance(self, budget, used):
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
            if review and review["read_ok"]:
                site = review["frame"]
                detail += (f"改前 {review['case']} 在 {site['path']}:{site['line']} 调用 {review['statement']}，"
                           f"{review['receiver']} 缺少 {review['attribute']}。先检查为何该类型进入通用算法，"
                           "分开处理断言与异常。优先核对构造、类型分派、正反操作和不适用时的回退。"
                           "避免给所有对象新增方法、把未知当成否定或无界枚举。"
                           "逐项核对题面中复现脚本未覆盖的操作，特别是反向调用、转换和无法判定的输入。")
                if review.get("rules"):
                    detail += f"已定位同类二元规则 {review['rules']}，检查是否遗漏对应类型组合。"
                if review.get("handlers"):
                    detail += (f"已读 {review['pair']['path']} 中的 {review['handlers']}。"
                               f"分别追踪 {review['types']} 的同型和混合调用。用相等输入、只改一侧的反例"
                               "和交换两侧后的结果推演默认分支，区分不等与无法判定。")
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
                if self.focused or self.phase == "edit":
                    if self.focused_reads >= FOCUSED_READS:
                        detail += "补读配额已用完，不能再读或搜索。"
                    else:
                        detail += "只能补读候选源码文件，不可继续搜索或列目录。"
        if self.steps_used == self.recovery_step:
            reason = {"connection": "连接中断", "timeout": "超时",
                      "blank": "连续返回空白正文"}[self.request_failures[-1]["reason"]]
            detail += f"上次请求{reason}，未执行动作。仅一次恢复机会，依据保留证据给出一个精简合法动作。"
        return f"控制阶段 {self.phase}。{remaining}{detail}"

    def _inspection_options(self, budget, used):
        if len(self.rounds) != 1 or not self._repair_can_inspect(budget, used):
            return {}
        remaining = {k: cap - self.repair_inspections[k] for k, cap in REPAIR_INSPECTION_LIMITS.items()}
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
        # A mixed decision can still edit. Leave room and allow the normal
        # single truncation retry to restore the full cap after a budget check.
        used = (last.get("llm") or {}).get("completion_tokens", 0)
        return 8192 if used >= 8192 else 12288

    def prompt_tools(self, budget, used):
        if not self.features["phase_tools"]:
            return None
        if self.phase == "review":
            allowed = {"replace_text", "edit_lines"}
        elif self.phase == "verify":
            allowed = {"run_visible_tests"}
        elif self.phase == "repair":
            options = self._inspection_options(budget, used)
            allowed = set(EDIT_TOOLS)
            if self.rounds[-1].get("warning"):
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
            elif self.focused_reads < FOCUSED_READS and self.candidates:
                allowed.add("read_lines")
            if self.phase == "edit" and self.can_show_diff:
                allowed.add("show_diff")
            if self.revision or (self.phase == "locate" and self.precheck_step is None):
                allowed.add("run_visible_tests")
            if self.read_sources:
                allowed.update(EDIT_TOOLS)
        return [name for name in self.enabled_specs if name in allowed]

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
            elif diagnostic.get("complete") and error and error.startswith("AttributeError:"):
                detail += f"\n异常 {error}。核对当前调用顺序与属性首次赋值位置，确认该路径已完成初始化。"
        if len(self.rounds) == 2:
            if repair["reason"] == "restored_group":
                return (detail + "第二轮已消除新增异常，但整组原始断言重现。保留异常修复，"
                        "回到上一处修改的上游检查共同分支，避免只改最后一步。"
                        "补读已结束，仅可编辑源码，随后按原参数复测全部用例。")
            hits = self.rounds[-1]["locations"]
            edits = sorted(EDIT_TOOLS & self.enabled_specs.keys())
            context = {"restored_failure": "修正后原始公开故障再次出现，复核新改动及其下游。",
                       "partial_exception": "上轮修改引入新异常。先纠正刚改的调用或撤销多余改动，保留已通过项。",
                       "warning_lost": "警告消失但返回码仍失败。修正原发出点，撤销掩盖诊断的改动。",
                       "partial_progress": "仅处理剩余失败，保留已通过的行为。"
                       }.get(repair["reason"], "同一诊断仍在，优先检查此前未改的发出点。")
            if len({hit["path"] for hit in hits}) > 1:
                context += "同文案对应多个位置，按调用路径核对是否需要在一次补丁中同步修改。"
            return (detail + f"第二轮：{context}当前已读位置（邻近发出语句、文案长度、修改关联）：{hits}。"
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

    def reject(self, action, history, history_limit, budget, used):
        """Return a reason if the proposed action must not be dispatched."""
        tool = action.tool
        if self.phase == "review":
            self.review_attempt = dict(step=self.steps_used, issues=dict(self.review_issues))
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
                if self.features["warning_guard"] and self.rounds[-1].get("warning"):
                    blocked = masking_edit(action)
                    if blocked:
                        self.blocked_edits.append(dict(step=self.steps_used, reason=blocked, tool=tool))
                        return "不能通过启动钩子或日志过滤隐藏现有诊断。请直接修正发出警告的源码分支。"
                return None
            if len(self.rounds) == 2:
                return self._repair_next(budget, used)
            inspection = self._repair_inspection(action)
            if inspection in self._inspection_options(budget, used):
                return None
            if self.features["compact_evidence"]:
                return "当前修正阶段不能执行此操作。请遵守本步剩余检查范围，或直接定向修改。"
            return "当前修正阶段不能执行此操作。" + self._repair_next(budget, used)
        if self.phase == "review":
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

    def refine_read(self, action, decision):
        """Run after phase and parameter validation. Never broaden a requested read."""
        if self.window is None or action.tool != "read_lines":
            return None
        coverage = self.window.missing(action.args)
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
        if step == review.get("search_step") and tool == "search_regex":
            review["pair"] = paired_rules(review, result, self._location_allowed)
            review["rules"] = list(dict.fromkeys(
                f"{row['path']}:{row['line']}" for row in result.get("matches", ())
                if self._location_allowed(row["path"])))[:8]
        if tool != "read_lines" or not result.get("lines") or not self._location_allowed(result["path"]):
            return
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
        site = review["frame"]
        if result["path"] == site["path"] and not review["read_ok"]:
            for row in result["lines"]:
                if row["line"] == site["line"] and re.search(
                        r"\." + re.escape(review["attribute"]) + r"\s*\(", row["text"]):
                    review.update(read_ok=True, observed_step=step, statement=row["text"].strip()[:200])
        if review["read_ok"] and not review.get("query"):
            review["query"] = dispatch_query(review, result["path"], result["lines"])

    def observe(self, action, observation, step, budget):
        tool = action.tool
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
            if (inspection is not None and observation.get("ok") and
                    (tool != "read_lines" or observation["result"].get("lines"))):
                self.repair_inspections[inspection] += 1
        elif tool == "read_lines" and (self.focused or self.phase == "edit"):
            self.focused_reads += 1
        result = observation.get("result") or {}
        if observation.get("ok") and tool in LOCATE_TOOLS:
            self._observe_consumer(tool, result, step)
            paths = {match.get("path") for key in ("matches", "definitions") for match in result.get(key, [])}
            if tool == "map_repository":
                paths.update(path for path, symbols in result["files"].items() if isinstance(symbols, list) and symbols)
            if tool == "read_lines" and result.get("lines"):
                paths.add(result["path"])
                if self.is_editable_path(result["path"]) and self._is_source(result["path"]):
                    self.read_sources.add(result["path"])
                    self.memory.remember(result["path"], result["lines"])
                    if (self.phase == "repair" and self.rounds[-1].get("read_step") == step
                            and not self.rounds[-1].get("trace_frame")):
                        repair = self.rounds[-1]
                        repair["locations"] = self.memory.rank(
                            repair["signature"], self.edited_sources, self._location_allowed, include_hints=False,
                            refresh_changed=repair["reason"] == "restored_failure")
                        repair["refreshed"] = any(hit["path"] == result["path"] for hit in repair["locations"])
            self.candidates.update(path for path in paths - self.candidates
                                   if isinstance(path, str) and self.is_editable_path(path))
        changes = [path for path in observation.get("source_changes", ()) if self._is_source(path)]
        if tool in EDIT_TOOLS and observation.get("ok") and changes:
            for path in changes:
                review = observation.get("python_review", {}).get(path, {})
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
                self._transition("retest", "repair_written")
            elif self.phase != "review":
                self.edits += 1
                if self.edits >= EDIT_BATCH:
                    self._transition("verify", "edit_batch_limit")
        if self.phase == "review" and self.review_attempt is not None:
            self.review_attempt.update(changed=changes, remaining=dict(self.review_issues))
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
        if not (matched or recovered or group or missing or partial or new_frame) or len(self.rounds) >= 2:
            previous["stop"] = "round_limit" if len(self.rounds) >= 2 else "unmatched_or_incomplete_evidence"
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
                          "partial_exception" if new_frame else "warning_lost" if missing else
                          "restored_group" if group else "partial_progress" if partial else
                          "restored_failure" if recovered else "repeat_diagnostic")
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

    def _passed(self):
        if self.regression_targets:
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
                    self.consumer = consumer_review(result, self.behavior_target, self._location_allowed)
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
            self.first_test_step = step
            self.first_test_paths = action.args.get("paths", [])
            self.first_test_outcome = self.verification_status = outcome
        if (self.phase == "verify" and outcome != "failed"
                and self._schedule_target_correction(action, observation, step, budget, outcome)):
            self.verification_status = "pending_target_check"
            return
        if outcome != "invalid":
            self.test_args = actual
        if self.phase == "verify":
            if outcome == "failed":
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
            "version": 11,
            "revision": "v11",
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
            "limits": {"location_actions": LOCATE_ACTIONS, "location_tokens": LOCATE_TOKENS,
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
