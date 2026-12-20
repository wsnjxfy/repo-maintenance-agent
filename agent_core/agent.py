"""The controller does not know the solution or have access to hidden tests."""

from dataclasses import dataclass, field
import json
import sys
import time
from typing import Protocol


AGENT_VERSION = "v1"


class PolicyBudgetExceeded(RuntimeError):
    """Raised by a policy when its model/token budget would be exceeded."""


class WorkflowBudgetReserved(PolicyBudgetExceeded):
    """A phased request must yield to a later stage."""


@dataclass(frozen=True)
class WorkflowBudget:
    remaining_steps: int
    remaining_actions: int
    remaining_seconds: float
    test_timeout: float


def _emit(message):
    """Print progress without crashing on non-UTF-8 consoles (e.g. cp1252 CI)."""
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        safe = message.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(safe, flush=True)


@dataclass
class Action:
    tool: str
    args: dict = field(default_factory=dict)
    phase: str = ""
    intent: str = ""
    note: dict | None = None


class Policy(Protocol):
    def next_action(self, history: list[dict]) -> Action | None:
        """A future model adapter can implement this exact interface."""
        ...


class Agent:
    def __init__(self, tools, max_steps=60, max_tool_errors=3):
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        if max_tool_errors < 1:
            raise ValueError("max_tool_errors must be positive")
        self.tools = tools
        self.max_steps = max_steps
        self.max_tool_errors = max_tool_errors

    @staticmethod
    def _ok(observation):
        """v2 uses ``ok``; legacy backends signal failure with an ``error`` key."""
        value = observation.get("ok")
        return "error" not in observation if value is None else bool(value)

    @staticmethod
    def _result(observation):
        result = observation.get("result")
        return result if isinstance(result, dict) else {}

    @classmethod
    def _fatal(cls, observation):
        if observation.get("fatal"):
            return True
        status = cls._result(observation).get("status", observation.get("status"))
        return status in {"environment_error", "test_load_error", "execution_timeout"}

    def _workflow_budget(self, step):
        return WorkflowBudget(self.max_steps - step + 1, **self.tools.workflow_budget())

    def _phased_action(self, policy, workflow, history, decision, budget, used):
        step = decision["step"]
        recovery = step == workflow.recovery_step
        view = policy.phased_view(history, compact=workflow.features["compact_context"],
                                  compact_evidence=workflow.features["compact_evidence"],
                                  read_ranges=workflow.features["read_ranges"], recovery=recovery)
        workflow.window = view.window
        phase_tools = workflow.prompt_tools(budget, used)
        cap = workflow.inspection_cap(history, phase_tools)
        edit_cap = workflow.first_edit_cap()
        if edit_cap and edit_cap < policy.max_tokens:
            decision["first_edit_cap"] = edit_cap
        if cap and cap < policy.max_tokens:
            decision["inspection_cap"] = cap
        decision.update(offered_tools=phase_tools, recovery=recovery, recent_events=view.count,
                        task_chars=len(view.task), original_task_chars=len(policy.task))

        def guard(consumed, estimate):
            return workflow.guard_request(self._workflow_budget(step), consumed, estimate)

        try:
            action = policy.next_action(history, guidance=workflow.guidance(budget, used, task=view.task),
                                        inspection_cap=cap, first_edit_cap=edit_cap,
                                        compact_prompt=workflow.features["compact_prompt"],
                                        connection_recovery=workflow.features["connection_recovery"],
                                        blank_recovery=workflow.features["blank_recovery"],
                                        adaptive_recovery=workflow.features["adaptive_recovery"],
                                        recovery_kind=workflow.request_failures[-1]["reason"] if recovery else "timeout",
                                        phase_tools=phase_tools, request_guard=guard, step_number=step, view=view)
        except Exception as exc:
            attempt = policy.attempt_log[-1] if policy.attempt_log else {}
            if workflow.request_failed(decision, attempt, exc, self._workflow_budget(step + 1)):
                return None
            raise
        if action is not None:
            workflow.guidance_used()
        if recovery:
            workflow.request_failures[-1]["outcome"] = "action_returned"
        return action

    def run(self, policy: Policy, trajectory_path, *, workflow=None):
        history = []
        status, reason = "budget_exhausted", "已达到工具调用步数上限。"
        tool_errors = 0
        with trajectory_path.open("w", encoding="utf-8") as log:
            for step in range(1, self.max_steps + 1):
                action_source = "model"
                decision_start = time.perf_counter()
                if workflow is not None:
                    decision = dict(step=step, phase=workflow.phase, dispatched=False)
                    workflow.decisions.append(decision)
                try:
                    if workflow is None:
                        action = policy.next_action(history)
                    else:
                        budget = self._workflow_budget(step)
                        used = policy.total_tokens + policy.unknown_tokens
                        action = workflow.before_step(step, budget, used)
                        if workflow.stop_reason:
                            status, reason = "incomplete", workflow.stop_reason
                            break
                        if action is not None:
                            action_source = "controller"
                        else:
                            action = self._phased_action(policy, workflow, history, decision, budget, used)
                            if action is None and decision.get("category") in {
                                    "request_timeout", "request_connection", "request_blank", "recovery_failed"}:
                                continue
                except WorkflowBudgetReserved as exc:
                    if workflow is None:
                        status, reason = "budget_exhausted", str(exc)
                        break
                    decision.update(error=str(exc))
                    workflow.redirect(str(exc))
                    if workflow.stop_reason:
                        status, reason = "incomplete", workflow.stop_reason
                        break
                    continue
                except PolicyBudgetExceeded as exc:
                    status, reason = "budget_exhausted", str(exc)
                    if workflow is not None:
                        decision.update(error=reason)
                    break
                except Exception as exc:
                    status, reason = "policy_failed", f"决策器错误：{type(exc).__name__}: {exc}"
                    if workflow is not None:
                        decision.update(error=reason)
                    break
                finally:
                    if workflow is not None:
                        decision.update(source=action_source, wait_seconds=time.perf_counter()-decision_start
                                        if action_source == "model" else 0)
                if action is None:
                    status, reason = "incomplete", "决策器结束，但尚未提交有效完成请求。"
                    break
                started = time.perf_counter()
                blocked = None
                redirected = False
                if workflow is not None:
                    budget = self._workflow_budget(step)
                    prior_phase = workflow.phase
                    if action_source == "model":
                        blocked = workflow.reject(action, history, policy.max_history, budget,
                                                  policy.total_tokens + policy.unknown_tokens)
                        if blocked and prior_phase == "edit" and workflow.phase == "verify":
                            direct = workflow.direct_test(action, budget, decision)
                            if direct:
                                action, blocked, action_source = direct, None, "controller"
                        elif not blocked:
                            blocked = workflow.refine_read(action, decision)
                    phase = workflow.phase
                    redirected = blocked is not None and phase != prior_phase
                try:
                    if blocked:
                        observation = {"ok": False, "tool": action.tool,
                                       "error": blocked, "kind": "workflow"}
                    else:
                        observation = self.tools.dispatch(action.tool, action.args)
                except Exception as exc:
                    observation = {"ok": False, "tool": action.tool,
                                   "error": f"{type(exc).__name__}: {exc}", "kind": "tool"}
                note = dict(action.note) if action.note else None
                if note is not None and step > 1:
                    note.setdefault("about_step", step - 1)
                event = {"step": step, "phase": action.phase, "intent": action.intent,
                         "note": note,
                         "action": {"tool": action.tool, "args": action.args},
                         "observation": observation,
                         "elapsed_ms": round((time.perf_counter() - started) * 1000)}
                if workflow is not None:
                    if blocked:
                        decision["category"] = ("read_reused" if decision.get("read_resolution") else
                                                "parameter" if "参数错误" in blocked else
                                                "handoff" if redirected else "phase_rejected")
                    elif not observation.get("ok"):
                        message = observation.get("error", "")
                        decision["category"] = ("permission" if message.startswith("PermissionError") else
                                                "edit_mismatch" if "matching old fragment" in message else "tool_error")
                    decision.update(tool=action.tool, dispatched=not blocked, tool_ms=0 if blocked else event["elapsed_ms"],
                                    error=observation.get("error"))
                    if not blocked:
                        workflow.observe(action, observation, step, self._workflow_budget(step + 1))
                    event.update(workflow_phase=phase, action_source=action_source,
                                 source_revision=workflow.revision)
                    if len(decision.get("missing_ranges", ())) > 1:
                        event["remaining_ranges"] = decision["missing_ranges"][1:]
                from_model = action_source == "model" or (workflow is not None and decision.get("direct_verify"))
                usage = getattr(policy, "last_usage", None) if from_model else None
                if usage:
                    event["llm"] = usage
                history.append(event)
                log.write(json.dumps(event, ensure_ascii=False) + "\n")
                log.flush()
                ok = self._ok(observation)
                detail = observation.get("status") or ("ok" if ok else "error")
                _emit(f"[{step:02d}] {action.phase}: {action.tool} -> {detail}")
                if workflow is not None and workflow.stop_reason:
                    status, reason = "incomplete", workflow.stop_reason
                    break
                if redirected:
                    tool_errors = 0
                if blocked:
                    # A controller rejection consumes a decision, without dispatching a tool.
                    continue
                if not ok:
                    kind = observation.get("kind", "tool")
                    if kind in {"budget", "timeout"}:
                        status = "budget_exhausted"
                        reason = observation.get("error") or "动作预算或墙钟耗尽。"
                        break
                    tool_errors += 1
                    if tool_errors >= self.max_tool_errors:
                        status = "policy_failed"
                        reason = (f"连续 {tool_errors} 次工具错误，最后一条："
                                  f"{observation.get('error', '')}")
                        break
                    # Recoverable: the error stays in history so the policy can correct it.
                    continue
                tool_errors = 0
                if self._fatal(observation):
                    status, reason = "incomplete", "测试未能完成，已停止；需根据日志判断环境或代码原因。"
                    break
                if action.tool == "finish":
                    result = self._result(observation)
                    accepted = observation.get("accepted", result.get("accepted"))
                    reason = (observation.get("reason") or result.get("reason")
                              or result.get("stop_reason") or "已提交完成请求。")
                    status = "incomplete" if accepted is False else "completed"
                    break
        if workflow is not None:
            workflow.stop_reason = workflow.stop_reason or reason
        return history, status, reason
