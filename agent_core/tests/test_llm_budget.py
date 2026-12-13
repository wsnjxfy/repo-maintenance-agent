"""Budget and token-cap tests for LLMPolicy (no network)."""

import json
from http.client import IncompleteRead
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_core.agent import Agent, PolicyBudgetExceeded
from agent_core.llm import LLMPolicy


def reply(tool="list_files", args=None):
    content = json.dumps({"tool": tool, "args": args or {"path": "."}})
    return {"choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


class BudgetTests(unittest.TestCase):
    def test_log_separates_transport_retry_partial_usage_and_parse_retry(self):
        partial = reply()
        partial["usage"] = {"prompt_tokens": 9}
        partial["choices"][0]["message"]["content"] = "invalid"
        responses = iter([IncompleteRead(b""), partial, reply()])

        def transport(payload):
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "attempts.jsonl"
            policy = self.policy(transport=transport, log_path=log, max_tokens=1024)
            policy.next_action([], request_guard=lambda *_: 5)
            records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["attempt_kind"] for row in records], ["initial", "transport", "parse"])
        self.assertIsNone(records[0]["usage"])
        self.assertEqual(records[1]["usage"], {"prompt_tokens": 9})
        self.assertEqual(records[1]["reserved_tokens"], 1024)
        self.assertEqual(policy.last_usage["unknown_attempts"], 2)
        self.assertEqual(policy.last_usage["transport_retries"], 1)
        self.assertEqual(policy.last_usage["parse_attempts"], 1)
        self.assertEqual(policy.total_tokens, 24)
        self.assertEqual(policy.unknown_tokens, sum(row["reserved_tokens"] for row in records))

    def test_unknown_usage_reserves_before_retry(self):
        def disconnected(payload):
            raise IncompleteRead(b'')

        for limits in ({'max_total_tokens': 30000}, {'budget_usd': '.03', 'output_price': 1.0}):
            with self.subTest(limits=limits):
                policy = self.policy(transport=disconnected, **limits)
                with self.assertRaises(PolicyBudgetExceeded):
                    policy.next_action([], request_guard=lambda *_: 5)
                self.assertEqual(policy.calls, 1)
                self.assertGreater(policy.unknown_tokens, policy.max_tokens)
                self.assertEqual(policy.total_tokens, 0)
                self.assertEqual(policy.spent_usd, 0)

    def test_deadline_and_retry_ceiling(self):
        def disconnected(payload):
            raise ConnectionResetError()

        policy = self.policy(transport=disconnected)
        with self.assertRaises(PolicyBudgetExceeded):
            policy.next_action([], request_guard=lambda *_: 0)
        self.assertEqual(policy.calls, 0)
        with self.assertRaises(ConnectionResetError):
            policy.next_action([], request_guard=lambda *_: 5)
        self.assertEqual(policy.calls, 2)
        self.assertTrue(all(attempt['unknown'] for attempt in policy.attempt_log))

    def test_phased_retry_does_not_double_output(self):
        truncated = reply()
        truncated['choices'][0]['finish_reason'] = 'length'
        responses = iter([truncated, reply()])
        policy = self.policy(transport=lambda _: next(responses), max_tokens=1024)
        policy.next_action([], request_guard=lambda *_: 5)
        self.assertEqual([item['max_tokens'] for item in policy.attempt_log], [1024, 1024])

    def policy(self, **kwargs):
        kwargs.setdefault("transport", lambda payload: reply())
        return LLMPolicy(task="Synthetic", api_key="test", model="fake",
                         toolset="toy-v2", **kwargs)

    def test_cost_budget_blocks_before_request(self):
        calls = []

        def transport(payload):
            calls.append(payload)
            return reply()

        policy = self.policy(transport=transport, budget_usd="0.000001",
                             input_price=1_000_000, output_price=1_000_000)
        with self.assertRaises(PolicyBudgetExceeded):
            policy.next_action([])
        self.assertEqual(calls, [])
        self.assertEqual(policy.calls, 0)

    def test_token_cap_blocks_before_request(self):
        policy = self.policy(max_total_tokens=10, max_tokens=4096)
        with self.assertRaises(PolicyBudgetExceeded):
            policy.next_action([])
        self.assertEqual(policy.calls, 0)

    def test_normal_request_accounts_usage(self):
        policy = self.policy(input_price=1.0, output_price=1.0)
        action = policy.next_action([])
        self.assertEqual(action.tool, "list_files")
        self.assertEqual(policy.total_tokens, 15)
        self.assertAlmostEqual(float(policy.spent_usd), 0.000015)

    def test_invalid_budget_rejected(self):
        with self.assertRaises(ValueError):
            self.policy(budget_usd="0")
        with self.assertRaises(ValueError):
            self.policy(max_total_tokens=0)


class _NoopTools:
    def dispatch(self, tool, args):
        raise AssertionError("budget stop should happen before dispatch")


class _BudgetStopPolicy:
    def next_action(self, history):
        raise PolicyBudgetExceeded("budget stop")


class AgentBudgetTests(unittest.TestCase):
    def test_agent_reports_budget_exhausted(self):
        with tempfile.TemporaryDirectory(prefix="hj10-budget-agent-") as temp:
            history, status, reason = Agent(_NoopTools(), max_steps=3).run(
                _BudgetStopPolicy(), Path(temp) / "trajectory.jsonl")
        self.assertEqual(history, [])
        self.assertEqual(status, "budget_exhausted")
        self.assertIn("budget stop", reason)
