"""Offline checks for v8-C behavior gates and bounded request recovery."""

import json
from pathlib import Path
import socket
import ssl
import unittest
from unittest.mock import patch
import urllib.error

from agent_core.agent import Action, WorkflowBudget
from agent_core.http_worker import exchange
from agent_core.tests import test_phased_workflow as f
from agent_core.workflow import PhasedWorkflow
from mvp.toy_task import ToyTask


def disconnect(_):
    raise urllib.error.URLError(ConnectionAbortedError())


def timeout(_):
    raise urllib.error.URLError(TimeoutError())


def task(**flags):
    return ToyTask(toolset="repo-v2", protocol=dict(
        test_timeout_seconds=60, prioritize_visible_tests=True, baseline_probe=True,
        visible_test_targets=(f.TARGET,), behavior_target=f.TARGET,
        regression_targets=(f.TEST_FILE,), phased_features=flags))


class PublicTests(f.FakeVisibleTests):
    def __call__(self, env, command, **kwargs):
        result = super().__call__(env, command, **kwargs)
        if "    return 6\n" in self.executions[-1][1]:
            path = next(x.partition("=")[2] for x in command if x.startswith("--junitxml="))
            Path(path).write_text(
                '<testsuite><testcase classname="test_requests" name="test_value">'
                '<failure message="AttributeError: missing setting"/></testcase></testsuite>',
                encoding="utf-8")
        return result


class V8CTests(unittest.TestCase):
    setUp = f.PhasedWorkflowTests.setUp
    run_fixture = f.PhasedWorkflowTests.run_fixture

    def test_disconnect_repair_retests_then_regression(self):
        tests = PublicTests()
        s, events, out, transport = self.run_fixture(
            [f.READ, f.replace(5, 6), f.TEST, disconnect, f.replace(6, 12)],
            task=task(), visible=tests, workflow="phased")
        flow = s["workflow"]
        self.assertEqual(flow["revision"], "v27")
        self.assertEqual([x[0] for x in tests.executions], [[f.TARGET]]*3 + [[f.TEST_FILE]])
        self.assertEqual(flow["verification"]["behavior"]["regression"], "passed")
        self.assertTrue(flow["verification"]["behavior"]["fixed"])
        self.assertEqual(flow["candidate_selection"]["selected"], "current")
        self.assertEqual(flow["timeouts"], [])
        self.assertEqual(flow["request_failures"][0]["outcome"], "action_returned")
        self.assertEqual(s["model_attempts"][-1]["kind"], "connection_recovery")
        self.assertIn("初始化", transport.payloads[-1]["messages"][-1]["content"])
        self.assertIn("连接中断", transport.payloads[-1]["messages"][-1]["content"])
        self.assertEqual(s["actions"], 7)
        self.assertEqual(sum(e["action"]["tool"] == "replace_text" for e in events), 2)
        self.assertIn(b"+    return 12", (out/"final.patch").read_bytes())

    def test_shared_recovery_exhaustion_and_implicit_freeze(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                s, _, out, transport = self.run_fixture(
                    [f.READ, f.replace(5, 6), f.TEST, disconnect, timeout],
                    task=task(candidate_guard=enabled), visible=PublicTests(), workflow="phased")
                flow = s["workflow"]
                self.assertEqual(len(transport.payloads), 5)
                self.assertEqual(s["status"], "policy_failed")
                self.assertEqual(s["actions"], 4)
                self.assertEqual(flow["request_failures"][-1]["outcome"], "already_used")
                self.assertEqual(s["unknown_reserved_tokens"],
                                 sum(a.get("reserved_tokens", 0) for a in s["model_attempts"]))
                raw = out/"controller/candidates/rejected.patch"
                self.assertEqual(raw.exists(), enabled)
                self.assertEqual(bool((out/"final.patch").read_bytes()), not enabled)
                if enabled:
                    self.assertIn(b"+    return 6", raw.read_bytes())
                    submission = json.loads((out/"controller/submission/submission.json").read_bytes())
                    self.assertEqual(submission["changes"], [])
                    self.assertEqual(submission["candidate_selection"]["selected"], "checkpoint")
                    self.assertIn("return 6", (out/"workspace/config.py").read_text())

    def test_adaptive_cap_with_partial_headroom_and_legacy_switch(self):
        for enabled, expected in ((True, 16384), (False, 8192)):
            with self.subTest(enabled=enabled):
                toy = ToyTask(toolset="repo-v2", protocol=dict(
                    phased_features=dict(adaptive_recovery=enabled)))
                s, _, _, transport = self.run_fixture(
                    [timeout, f.FINISH], task=toy, workflow="phased",
                    policy_options=dict(max_total_tokens=128000, max_tokens=32768))
                self.assertEqual([p["max_tokens"] for p in transport.payloads], [32768, expected])
                self.assertEqual(s["model_calls"], 2)
                self.assertEqual(s["model_attempts"][-1]["kind"], "timeout_recovery")

    def test_truncated_recovery_stops_without_a_third_send(self):
        def truncated(payload):
            return dict(choices=[dict(message=dict(content=""), finish_reason="length")],
                        usage=dict(prompt_tokens=5, completion_tokens=payload["max_tokens"]))
        s, events, _, transport = self.run_fixture(
            [disconnect, truncated], workflow="phased",
            policy_options=dict(max_total_tokens=480000, max_tokens=32768, budget_usd=".50",
                                input_price=.30, output_price=1.20))
        self.assertEqual([p["max_tokens"] for p in transport.payloads], [32768, 32768])
        self.assertEqual(s["tokens"]["completion"], 32768)
        self.assertEqual(s["status"], "policy_failed")
        self.assertEqual(events, [])

    def test_regression_budget_is_checked_before_dispatch(self):
        flow = PhasedWorkflow(bool, 480000, 120, is_readable_file=bool, is_readable_path=bool,
                              behavior_target=f.TARGET, baseline_probe=True,
                              regression_targets=(f.TEST_FILE,),
                              prioritize_visible_tests=True, visible_test_targets=(f.TARGET,))
        flow.phase = "regression"
        self.assertIsNone(flow.before_step(5, WorkflowBudget(10, 10, 59, 60), 100))
        self.assertEqual(flow.verification_status, "incomplete")
        self.assertEqual(flow.probe["regression"], "withheld")

    def test_permanent_errors_do_not_start_recovery(self):
        errors = (urllib.error.HTTPError("https://invalid", 401, "", {}, None),
                  urllib.error.HTTPError("https://invalid", 429, "", {}, None),
                  urllib.error.URLError(ssl.SSLCertVerificationError()),
                  RuntimeError("Model connection failed"))
        for error in errors:
            def fail(_):
                raise error
            with self.subTest(error=type(error)):
                s, _, _, transport = self.run_fixture([fail], workflow="phased")
                self.assertEqual(s["workflow"]["request_failures"], [])
                self.assertEqual(len(transport.payloads), 1)
                self.assertEqual(s["actions"], 0)

    def test_http_worker_classifies_wrapped_errors_without_details(self):
        for cause, key in ((ConnectionRefusedError(), "connection"), (TimeoutError(), "timeout"),
                           (ConnectionResetError(), "transient"),
                           (socket.gaierror(socket.EAI_AGAIN, "dns"), "connection"),
                           (ssl.SSLCertVerificationError(), "permanent")):
            with patch("urllib.request.urlopen", side_effect=urllib.error.URLError(cause)):
                self.assertEqual(exchange("https://invalid", "secret", {}, 5), {key: True})

    def test_missing_or_different_cases_cannot_turn_green(self):
        budget = WorkflowBudget(10, 10, 600, 60)
        base = dict(command=["pytest", "--junitxml=x", f.TARGET], timeout_seconds=60, status="failed",
                    returncode=1, passed=0, failed=1, collected=1, junit_case_records=1, case_set_sha256="a")
        for change in (dict(skipped=1), dict(collected=2), dict(case_set_sha256="b"),
                       dict(timeout_seconds=20), dict(command=["pytest", f.TARGET])):
            flow = PhasedWorkflow(bool, 480000, 120, is_readable_file=bool, is_readable_path=bool,
                                  behavior_target=f.TARGET, baseline_probe=True,
                                  prioritize_visible_tests=True, visible_test_targets=(f.TARGET,))
            test = Action("run_visible_tests", f.TEST["args"])
            flow.observe(test, dict(ok=True, result=base), 1, budget)
            flow.phase = "verify"
            flow.revision = 1
            new = dict(base, status="passed", returncode=0, failed=0, passed=1)
            flow.observe(test, dict(ok=True, result={**new, **change}), 3, budget)
            self.assertEqual(flow.verification_status, "invalid")
            self.assertFalse(flow.probe["fixed"])
