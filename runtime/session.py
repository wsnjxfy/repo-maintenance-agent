"""Run lifecycle: phase, budget, wall clock, integrity audit and finish export."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from contracts.config import test_timeout_seconds
from contracts.patch import parse_patch_paths
from runtime import fsguard
from runtime.candidates import CandidateGuard
from tools import handlers
from tools.python_review import review


_SOURCE_EDIT_TOOLS = frozenset({
    "replace_text", "edit_lines", "create_file", "revert_file", "apply_patch",
})


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


class Session:
    def __init__(self, env, controller, protocol, specs, allowed, initial_manifest=None,
                 *, track_source_edits=False):
        self.env = env
        self.controller = Path(controller)
        self.controller.mkdir(parents=True, exist_ok=True)
        (self.controller / "outputs").mkdir(exist_ok=True)
        self.protocol = dict(protocol)
        self.track_source_edits = track_source_edits
        self.guard = None
        self._python_baselines = {}
        self.specs = specs
        self.allowed = set(allowed)
        self.initial = initial_manifest if initial_manifest is not None else env.manifest()
        self.state_path = self.controller / "state.json"
        self.state = {
            "phase": "prepared", "action_count": 0, "event_count": 0,
            "started_at": None, "last_visible_tests": None, "violations": [],
        }
        self.deadline = None
        self.ctx = handlers.HandlerContext(
            specs=specs, allowed=self.allowed, outputs=self.controller / "outputs",
            python=env.python,
            initial_paths=frozenset(self.initial),
            visible_test_targets=tuple(self.protocol.get("visible_test_targets", ())),
            test_timeout=float(self.protocol.get("test_timeout_seconds")
                               or test_timeout_seconds()),
        )

    # --- lifecycle ---------------------------------------------------------
    def protect_candidate(self, target, *, warning_guard=False, partial_guard=False,
                          variant_target=None, regression_targets=(), syntax_checkpoint=False):
        self.guard = CandidateGuard(self.controller / "candidates", target, warning_guard=warning_guard,
                                    partial_guard=partial_guard, variant_target=variant_target,
                                    regression_targets=regression_targets, syntax_checkpoint=syntax_checkpoint)

    def activate(self):
        if self.state["phase"] != "prepared":
            raise ValueError("Only a prepared session can be activated")
        self.state["phase"] = "active"
        self.state["started_at"] = _now()
        self.deadline = time.monotonic() + float(self.protocol.get("wall_time_seconds", 1200))
        self._save()
        return self.state

    def workflow_budget(self) -> dict:
        """Report the action and wall-time budget available to the workflow."""
        remaining_seconds = (float(self.protocol.get("wall_time_seconds", 1200))
                             if self.deadline is None else self.deadline - time.monotonic())
        return {
            "remaining_actions": max(0, int(self.protocol.get("max_actions", 30))
                                     - self.state["action_count"]),
            "remaining_seconds": max(0.0, remaining_seconds),
            "test_timeout": self.ctx.test_timeout,
        }

    def is_editable_path(self, path: str) -> bool:
        """Check workspace path safety and file visibility without changing state."""
        return self._editable_target(path) is not None

    def _editable_target(self, path):
        if not isinstance(path, str) or not self.env.is_editable(path):
            return None
        try:
            target = self.env.resolve(path)
            relative = target.relative_to(self.env.workspace).as_posix()
        except (ValueError, OSError):
            return None
        if self.env.is_editable(relative):
            return target, relative
        return None

    def _save(self):
        _write_json(self.state_path, self.state)

    def _result(self, action, args, observation, event_id):
        event = {"event_id": event_id, "action": action, "args": args,
                 "status": observation.get("status", "ok" if observation.get("ok") else "error"),
                 "ok": bool(observation.get("ok")), "phase": self.state["phase"],
                 "action_count": self.state["action_count"], "at": _now()}
        with (self.controller / "actions.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._save()

    def _edit_arguments(self, action, args):
        if not isinstance(args, Mapping):
            return ()
        if action != "apply_patch":
            return (args.get("path"),)
        patch = args.get("patch")
        if not isinstance(patch, str) or len(patch) > handlers.MAX_PATCH_BYTES:
            return ()
        try:
            return parse_patch_paths(patch)
        except ValueError:
            # The handler will return the normal validation error.
            return ()

    def _source_snapshot(self, paths, python=None):
        snapshot = {}
        for path in paths:
            resolved = self._editable_target(path)
            if resolved is None:
                continue
            target, relative = resolved
            if target.suffix in (".pyc", ".pyo") or target.name == ".coverage":
                continue
            try:
                if target.is_file():
                    data = target.read_bytes()
                    snapshot[relative] = _sha(data)
                    if (python is not None and target.suffix == ".py" and len(data) <= 512_000
                            and len(python) < 12 and self.env.is_readable(relative)):
                        python[relative] = data
                elif not target.exists():
                    snapshot[relative] = None
            except OSError:
                # A missing fingerprint must not be mistaken for a deletion.
                continue
        return snapshot

    # --- dispatch ----------------------------------------------------------
    def dispatch(self, action, args=None):
        args = args or {}
        spec = self.specs.get(action)
        if spec is None or action not in self.allowed:
            return {"ok": False, "tool": action, "error": "Unknown workspace tool", "kind": "tool"}
        if self.state["phase"] != "active":
            return {"ok": False, "tool": action, "error": "Run is not active", "kind": "tool"}
        if action != "finish":
            if self.state["action_count"] >= int(self.protocol.get("max_actions", 30)):
                return {"ok": False, "tool": action, "error": "Workspace action limit reached", "kind": "budget"}
            if self.deadline is not None and time.monotonic() >= self.deadline:
                return {"ok": False, "tool": action, "error": "Trial wall-time limit reached", "kind": "timeout"}

        self.state["event_count"] += 1
        event_id = self.state["event_count"]
        self.ctx.event_id = event_id
        before = self.env.manifest() if spec.get("executes_code") else None
        if action == "finish":
            observation = handlers.dispatch("finish", self.env, self.ctx, args)
            if observation.get("ok"):
                submission = self._finish(observation["result"]["reason"])
                observation["result"] = {"finished": True, "accepted": None,
                                         "reason": observation["result"]["reason"],
                                         "submission": submission}
                self.state["phase"] = "finished"
            self._result(action, args, observation, event_id)
            return observation

        track_edit = self.track_source_edits and action in _SOURCE_EDIT_TOOLS
        if track_edit:
            before_python, after_python = {}, {}
            source_before = self._source_snapshot(self._edit_arguments(action, args), before_python)
        env = self.env
        if action == "run_visible_tests":
            env = env.for_visible_tests(self.deadline)
        observation = handlers.dispatch(action, env, self.ctx, args)
        if track_edit and observation.get("ok"):
            source_after = self._source_snapshot(source_before, after_python)
            observation["source_changes"] = sorted(
                name for name in source_before.keys() & source_after.keys()
                if source_before[name] != source_after[name]
            )
            # This is part of the counted edit, like the existing syntax check.
            # No extra model action, filesystem traversal or command is dispatched.
            reviews = {}
            for name in observation["source_changes"]:
                if name not in after_python:
                    continue
                if source_before[name] is not None and name not in before_python:
                    continue
                old = before_python.get(name, b"")
                if name not in self._python_baselines and len(self._python_baselines) >= 24:
                    continue
                original = self._python_baselines.setdefault(name, old)
                features = self.protocol.get("phased_features") or {}
                reviews[name] = review(original, old, after_python[name],
                                       decorator_names=features.get("decorator_names", True),
                                       bare_names=features.get("bare_names", True))
            if reviews:
                observation["python_review"] = reviews
            if self.guard:
                self.guard.observe_edit(observation["source_changes"], reviews, source_after)
        if spec.get("executes_code"):
            after = self.env.manifest()
            changed = fsguard.changes(before, after)
            violations = sorted(name for name in changed if self.env.is_protected(name))
            if violations:
                self.state["violations"] = sorted(set(self.state["violations"]) | set(violations))
            if observation.get("ok"):
                self.state["last_visible_tests"] = observation.get("result")
            if self.guard and action == "run_visible_tests":
                if observation.get("ok") and not changed and not self.state["violations"]:
                    self.guard.observe(self.env, self.initial, after, observation["result"], event_id)
                else:
                    self.guard.invalidate_test()
        self.state["action_count"] += 1
        self._result(action, args, observation, event_id)
        return observation

    # --- finish ------------------------------------------------------------
    def finalize(self, reason="stopped without finish"):
        """Export the current workspace even if the agent never called finish."""
        if self.state["phase"] == "finished":
            return self.state
        result = self._finish(reason)
        self.state["phase"] = "finished"
        self.state["finished_at"] = result["completed_at"]
        self._save()
        return result

    def _finish(self, reason):
        current = self.env.manifest()
        changed = fsguard.changes(self.initial, current)
        violations = sorted(name for name in changed if self.env.is_protected(name))
        submission_dir = self.controller / "submission"
        submission_dir.mkdir(exist_ok=True)
        patch = submission_dir / "final.patch"
        self.env.export_patch(patch)
        data = patch.read_bytes()
        result = {"reason": reason, "patch": str(patch), "patch_sha256": _sha(data),
                  "changes": sorted(changed), "protected_violations": violations,
                  "workspace_digest": fsguard.digest(current),
                  "visible_tests": self.state.get("last_visible_tests"),
                  "completed_at": _now()}
        if self.guard and not self.state["violations"]:
            self.guard.select(patch, result)
        _write_json(submission_dir / "submission.json", result)
        return result
