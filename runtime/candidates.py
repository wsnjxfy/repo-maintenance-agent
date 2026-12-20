"""Protect a tested patch only when the same public cases strictly deteriorate."""

from hashlib import sha256
import re
import subprocess

from contracts.public_cases import (
    changed_exception, exception_trace, lost_warning, progress, residual, warning_assertion,
)
from runtime import fsguard


def public_result(result):
    command = result.get("command", ())
    index = next((i for i, arg in enumerate(command) if arg.startswith("--junitxml=")), None)
    count = result.get("junit_case_records")
    cases = result.get("failure_cases", ())
    failed = result.get("failed")
    if (index is None or not command[index+1:] or not result.get("timeout_seconds")
            or not count or count != result.get("collected") or not result.get("case_set_sha256")
            or failed != len(cases) or result.get("passed", 0) + failed != count
            or any(result.get(key) for key in ("errors", "timed_out", "skipped"))
            or result.get("status") != ("failed" if failed else "passed")
            or result.get("returncode") != int(bool(failed))):
        return None
    failures = {}
    for case in cases:
        detail = case.get("diagnostic", {})
        name = case.get("name")
        if not name or name in failures or not detail.get("complete"):
            return None
        # A fresh exception in a formerly executable assertion is a regression.
        if not detail.get("exception") and not detail.get("body"):
            return None
        failures[name] = 2 if detail.get("exception") else 1
    key = (tuple(command[index+1:]), result["timeout_seconds"], result["case_set_sha256"])
    return key, failures


def worse(current, previous):
    return current != previous and all(current.get(k, 0) >= v for k, v in previous.items())


class CandidateGuard:
    def __init__(self, directory, target, *, warning_guard=False, partial_guard=False,
                 variant_target=None, regression_targets=(), syntax_checkpoint=False):
        self.target = target
        self.syntax_checkpoint = syntax_checkpoint
        self.syntax_issues = {}
        self.variant_target = variant_target
        self.regression_targets = tuple(regression_targets)
        self.pending = self.challenge_best = self.challenge_rejected = None
        self.warning_guard = warning_guard
        self.partial_guard = partial_guard
        self.baseline = None
        self.directory = directory
        self.best = None
        self.regressed = None
        self.audit = dict(selected="current", checks=[])

    def invalidate_test(self):
        self.pending = self.regressed = self.challenge_rejected = None

    def observe_edit(self, changes, reviews, hashes):
        """Bind compiler diagnostics to the exact post-edit bytes, including later repairs."""
        if not self.syntax_checkpoint:
            return
        for path in changes:
            self.syntax_issues.pop(path, None)
            report = reviews.get(path, {})
            if not hashes.get(path) or report.get("truncated", True):
                continue
            for issue in report.get("findings", ()):
                if (issue.get("kind") == "syntax" and issue.get("detail")
                        and type(issue.get("line")) is int and issue["line"] > 0):
                    self.syntax_issues[path] = (hashes[path], issue["line"], issue["detail"])
                    break

    def _syntax_failure(self, env, initial, manifest, result, event):
        """An import failure is comparable only with independent local compiler evidence."""
        if (not self.syntax_issues or not self.best or not self.best["patch"]
                or result.get("status") != "error" or not result.get("returncode")
                or result.get("timed_out") or result.get("junit_case_records") != 0
                or result.get("collected") or result.get("skipped")):
            return
        command = result.get("command", ())
        index = next((i for i, t in enumerate(command) if t.startswith("--junitxml=")), None)
        if index is None or (tuple(command[index+1:]), result.get("timeout_seconds")) != self.best["key"][:2]:
            return
        changes = fsguard.changes(initial, manifest)
        if any(env.is_protected(p) for p in changes):
            return
        stderr = result.get("stderr", "").replace("\\", "/")
        for path, (digest, line, detail) in self.syntax_issues.items():
            if (path not in changes or manifest.get(path) != digest or not env.is_readable(path)
                    or not re.search(r'File "(?:[^"\n]*/)?' + re.escape(path) + r'", line ' + str(line)
                                     + r'\b[^\n]*\n(?:[^\n]*\n){0,3}(?:E\s+)?\s*SyntaxError: '
                                     + re.escape(detail) + r'\s*$', stderr)):
                continue
            current = fsguard.digest(manifest)
            if current != self.best["digest"]:
                self.regressed = dict(event=event, digest=current, outcome="syntax_error", path=path, line=line)
                self.audit["checks"].append(self.regressed)
            return

    def _challenge_result(self, manifest, result, event):
        """Require complete primary -> challenge -> regression on one identical tree."""
        candidate, self.pending = self.pending, None
        if not candidate or fsguard.digest(manifest) != candidate["digest"]:
            return
        command = result.get("command", ())
        index = next((i for i, t in enumerate(command) if t.startswith("--junitxml=")), None)
        count = result.get("junit_case_records")
        cases = result.get("case_set_sha256")
        passed, failed = result.get("passed"), result.get("failed")
        if (index is None or not cases or not count or count != result.get("collected")
                or any(result.get(key) for key in ("errors", "timed_out", "skipped"))
                or any(type(n) is not int or n < 0 for n in (passed, failed)) or passed+failed != count
                or result.get("timeout_seconds") != candidate["key"][1]
                or result.get("status") != ("failed" if failed else "passed")
                or result.get("returncode") != int(bool(failed))):
            return
        targets = tuple(command[index+1:])
        if targets == (self.variant_target,) and "variant" not in candidate:
            candidate.update(variant=(cases, count), failed=failed)
            self.pending = candidate
        elif targets == self.regression_targets and "variant" in candidate and not failed:
            candidate.update(regression=(cases, count), completed=event)
            best = self.challenge_best
            entry = dict(event=event, primary=candidate["event"], failed=candidate["failed"])
            self.audit.setdefault("variant_checks", []).append(entry)
            if best and any(candidate[k] != best[k] for k in ("key", "variant", "regression")):
                entry["outcome"] = "incomparable"
            elif best and candidate["failed"] > best["failed"] and best["digest"] != candidate["digest"]:
                entry["outcome"] = "variant_regression"
                self.challenge_rejected = candidate
            elif not best or candidate["failed"] < best["failed"]:
                entry["outcome"] = "checkpoint"
                self.challenge_best = candidate
            else:
                entry["outcome"] = "tie"

    def observe(self, env, initial, manifest, result, event):
        self.regressed = self.challenge_rejected = None
        if self.variant_target and self.pending:
            self._challenge_result(manifest, result, event)
        evidence = public_result(result)
        if self.syntax_checkpoint and not evidence:
            self._syntax_failure(env, initial, manifest, result, event)
        if not evidence or evidence[0][0] != (self.target,):
            return
        key, failures = evidence
        before = self.best
        changes = sorted(fsguard.changes(initial, manifest))
        if any(env.is_protected(name) for name in changes):
            return
        digest = fsguard.digest(manifest)
        check = dict(event=event, digest=digest, cases=key[2], failures=failures)
        self.audit["checks"].append(check)
        outcome = "checkpoint"
        diagnostic = warning_assertion(result) if self.warning_guard else None
        if self.partial_guard and not before and not changes:
            self.baseline = residual(result)
        partial = progress(self.baseline, residual(result)) if self.baseline and changes else None
        trace = exception_trace(result, self.target) if partial else None
        if before:
            if key != before["key"]:
                check["outcome"] = "incomparable"
                return
            lost = lost_warning(before["diagnostic"], diagnostic)
            change = None
            if before["partial"] and failures == before["failures"]:
                change = changed_exception(before["trace"], exception_trace(result, self.target),
                                           fsguard.changes(before["manifest"], manifest))
            if change:
                check.update(frame=change, prior_exception=before["trace"]["kind"])
                outcome = "partial_exception"
                if digest != before["digest"]:
                    self.regressed = check
            elif lost or worse(failures, before["failures"]):
                outcome = "warning_lost" if lost else "regression"
                if digest != before["digest"]:
                    self.regressed = check
            elif (diagnostic and diagnostic["warnings"] and diagnostic == before["diagnostic"]
                  and failures == before["failures"]):
                # Preserve the latest non-masking edit when the same warning persists.
                outcome = "warning_checkpoint"
            elif not worse(before["failures"], failures):
                outcome = "no_dominance"
        check["outcome"] = outcome
        path = self.directory / f"tested-{event}.patch"
        try:
            self.directory.mkdir(exist_ok=True)
            env.export_patch(path)
            patch = path.read_bytes()
        except (OSError, ValueError, subprocess.SubprocessError):
            check["snapshot_unavailable"] = True
            return
        check.update(patch_sha256=sha256(patch).hexdigest())
        if self.variant_target and not failures and patch and outcome in {"checkpoint", "no_dominance"}:
            self.pending = dict(check, key=key, changes=changes, result=result, patch=patch)
        if outcome in {"checkpoint", "warning_checkpoint"}:
            if partial and patch:
                check["partial"] = partial
            self.best = dict(check, key=key, changes=changes, result=result, patch=patch,
                             partial=check.get("partial"), trace=trace, diagnostic=diagnostic,
                             manifest=dict(manifest) if partial else None)

    def select(self, patch, result):
        bad, best = self.regressed, self.best
        if self.challenge_rejected:
            best = self.challenge_best
            bad = dict(self.challenge_rejected, outcome="variant_regression")
        if bad and result["workspace_digest"] == bad["digest"] and not result["protected_violations"]:
            raw = self.directory / "rejected.patch"
            raw.write_bytes(patch.read_bytes())
            reason = "public_regression" if bad["outcome"] == "regression" else bad["outcome"]
            self.audit.update(selected="checkpoint", reason=reason,
                              selected_event=best["event"], rejected_event=bad["event"],
                              rejected_sha256=result["patch_sha256"], rejected_digest=bad["digest"])
            patch.write_bytes(best["patch"])
            result.update(patch_sha256=best["patch_sha256"], changes=best["changes"],
                          workspace_digest=best["digest"], visible_tests=best["result"])
        result["candidate_selection"] = self.audit
