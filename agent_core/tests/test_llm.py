"""LLM adapter tests (moved from mvp/tests)."""

import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
import urllib.error
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_core.llm import PROMPT_VERSION, LLMPolicy, load_env, policy_from_env


class TestLLMPolicy(unittest.TestCase):
    """Adapter behavior with fake transports and a loopback-only server."""

    def test_loopback_deadline_disconnect_and_format_fallback(self):
        sent = []
        closed = threading.Event()
        body = json.dumps(self.reply('{"tool":"finish","args":{"reason":"done"}}')).encode()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                sent.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                mode = self.server.mode
                self.server.mode = 'ok'
                status = {'format': 400, 'auth': 401}.get(mode, 200)
                data = b'response_format' if status == 400 else body
                self.send_response(status)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                if mode == 'slow':
                    try:
                        for byte in data:
                            self.wfile.write(bytes([byte]))
                            time.sleep(.05)
                    except OSError:
                        closed.set()
                else:
                    self.wfile.write(data[:5] if mode == 'short' else data)

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, mock.patch.dict(
                os.environ, {'NO_PROXY': '*'}):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for mode in ('ok', 'short', 'format', 'auth', 'slow'):
                    with self.subTest(mode=mode):
                        server.mode = mode
                        policy = LLMPolicy('test', model='fake', api_key='fake', timeout=5,
                                           base_url=f'http://127.0.0.1:{server.server_port}')
                        def decide():
                            return policy.next_action([], request_guard=lambda *_: 1.5 if mode == 'slow' else 5)
                        if mode == 'slow':
                            started = time.monotonic()
                            with self.assertRaises(TimeoutError):
                                decide()
                            self.assertLess(time.monotonic()-started, 4)
                            self.assertTrue(closed.wait(2))
                        elif mode == 'auth':
                            with self.assertRaises(urllib.error.HTTPError):
                                decide()
                        else:
                            self.assertEqual(decide().tool, 'finish')
                        self.assertEqual(policy.calls, 2 if mode in ('short', 'format') else 1)
                        if mode == 'format':
                            self.assertNotIn('response_format', sent[-1])
                        if mode == 'short':
                            self.assertEqual(policy.attempt_log[-1]['kind'], 'transport')
                            self.assertEqual(policy.total_tokens, 15)
                            self.assertGreater(policy.unknown_tokens, 0)
            finally:
                server.shutdown()
                thread.join()

    def test_default_env_path_points_to_repository_root(self):
        expected = Path(__file__).resolve().parents[2] / ".env"
        environment = {
            "LLM_API_KEY": "offline-test-key",
            "LLM_MODEL": "offline-test-model",
            "LLM_BASE_URL": "https://example.test/v1",
        }
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch("agent_core.llm.load_env") as loader:
            policy = policy_from_env("t")
        loader.assert_called_once_with(expected)
        self.assertEqual(policy.api_key, "offline-test-key")
        self.assertEqual(policy.endpoint, "https://example.test/v1/chat/completions")

    @staticmethod
    def reply(content, prompt=10, completion=5, finish_reason="stop"):
        return {"choices": [{"message": {"content": content},
                             "finish_reason": finish_reason}],
                "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}

    def test_parses_tool_call_and_records_usage(self):
        sent = []

        def transport(payload):
            sent.append(payload)
            return self.reply('{"tool": "run_visible_tests", "args": {}}')

        policy = LLMPolicy(task="t", model="m", transport=transport)
        action = policy.next_action([])
        self.assertEqual((action.tool, action.args, action.phase), ("run_visible_tests", {}, "验证"))
        self.assertEqual(policy.calls, 1)
        self.assertEqual(policy.last_usage["prompt_tokens"], 10)
        self.assertEqual(policy.last_usage["attempts"], 1)
        self.assertIsNone(policy.last_usage["last_error"])
        self.assertIn("run_visible_tests", sent[0]["messages"][0]["content"])

    def test_retries_once_then_succeeds(self):
        replies = iter([self.reply("not json"),
                        self.reply('{"tool": "finish", "args": {"reason": "ok"}}')])
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: next(replies))
        self.assertEqual(policy.next_action([]).tool, "finish")
        self.assertEqual(policy.calls, 2)
        self.assertEqual(policy.last_usage["prompt_tokens"], 20)
        self.assertEqual(policy.last_usage["attempts"], 2)
        self.assertTrue(policy.last_usage["last_error"].startswith("JSONDecodeError"))

    def test_truncated_reply_retries_with_doubled_budget(self):
        sent = []
        replies = iter([
            self.reply("", completion=100, finish_reason="length"),
            self.reply('{"tool": "finish", "args": {"reason": "ok"}}'),
        ])

        def transport(payload):
            sent.append(payload)
            return next(replies)

        policy = LLMPolicy(task="t", model="m", max_tokens=100, transport=transport)
        action = policy.next_action([])
        self.assertEqual(action.tool, "finish")
        self.assertEqual([payload["max_tokens"] for payload in sent], [100, 200])
        self.assertEqual(policy.last_usage["truncated_retries"], 1)
        self.assertIn("truncated", policy.last_usage["last_error"])

    def test_persistent_truncation_reports_max_tokens(self):
        policy = LLMPolicy(
            task="t", model="m", max_tokens=100, max_truncated_retries=1,
            transport=lambda payload: self.reply("", completion=100,
                                                 finish_reason="length"))
        with self.assertRaisesRegex(RuntimeError, "max_tokens 截断"):
            policy.next_action([])
        self.assertEqual(policy.calls, 2)
        self.assertEqual(policy.last_usage["truncated_retries"], 1)
        self.assertIn("finish_reason=length", policy.last_usage["last_error"])

    def test_empty_content_at_budget_is_treated_as_truncation(self):
        sent = []
        replies = iter([
            self.reply("", completion=100, finish_reason=None),
            self.reply('{"tool": "finish", "args": {"reason": "ok"}}'),
        ])

        def transport(payload):
            sent.append(payload)
            return next(replies)

        policy = LLMPolicy(task="t", model="m", max_tokens=100, transport=transport)
        self.assertEqual(policy.next_action([]).tool, "finish")
        self.assertEqual([payload["max_tokens"] for payload in sent], [100, 200])

    def test_unknown_tool_fails_after_two_attempts(self):
        policy = LLMPolicy(task="t", model="m",
                           transport=lambda payload: self.reply('{"tool": "shell", "args": {}}'))
        with self.assertRaises(RuntimeError):
            policy.next_action([])
        self.assertEqual(policy.calls, 2)
        self.assertEqual(policy.last_usage["attempts"], 2)
        self.assertIn("not enabled", policy.last_usage["last_error"])

    def test_explicit_tool_subset_drives_prompt_and_validation(self):
        sent = []

        def transport(payload):
            sent.append(payload)
            return self.reply('{"tool": "list_files", "args": {"path": "."}}')

        policy = LLMPolicy(task="t", model="m", transport=transport,
                           tools=["list_files", "finish"])
        action = policy.next_action([])
        self.assertEqual(action.tool, "list_files")
        system = sent[0]["messages"][0]["content"]
        self.assertIn("- list_files(", system)
        # A tool that exists in the catalog but is not in this run's subset is
        # absent from the advertised tool table.
        self.assertNotIn("- read_lines(", system)

    def test_tool_outside_subset_is_rejected(self):
        policy = LLMPolicy(
            task="t", model="m", tools=["list_files", "finish"],
            transport=lambda payload: self.reply('{"tool": "replace_text", "args": {}}'))
        with self.assertRaises(RuntimeError):
            policy.next_action([])
        self.assertIn("not enabled", policy.last_usage["last_error"])

    def test_call_log_records_every_attempt(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "llm_calls.jsonl"
            replies = iter([self.reply("not json"),
                            self.reply('{"tool": "finish", "args": {"reason": "ok"}}')])
            policy = LLMPolicy(task="t", model="m",
                               transport=lambda payload: next(replies), log_path=path)
            policy.next_action([])
            records = [json.loads(line)
                       for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([record["attempt"] for record in records], [1, 2])
        self.assertIn("JSONDecodeError", records[0]["error"])
        self.assertIsNone(records[1]["error"])
        self.assertTrue(records[0]["messages"][0]["content"].startswith("你是仓库维护 agent"))
        self.assertEqual(records[1]["raw_content"],
                         '{"tool": "finish", "args": {"reason": "ok"}}')
        self.assertEqual(records[1]["step"], 1)
        self.assertEqual(records[1]["finish_reason"], "stop")
        self.assertFalse(records[0]["truncated"])

    def test_call_log_marks_truncated_attempt(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "llm_calls.jsonl"
            replies = iter([self.reply("", completion=10, finish_reason="length"),
                            self.reply('{"tool": "finish", "args": {"reason": "ok"}}')])
            policy = LLMPolicy(task="t", model="m", max_tokens=10,
                               transport=lambda payload: next(replies), log_path=path)
            policy.next_action([])
            records = [json.loads(line)
                       for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(records[0]["truncated"])
        self.assertEqual(records[0]["finish_reason"], "length")
        self.assertIn("truncated", records[0]["error"])
        self.assertFalse(records[1]["truncated"])

    def test_accepts_json_code_fence(self):
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(
            '```json\n{"tool": "run_visible_tests", "args": {}}\n```'))
        self.assertEqual(policy.next_action([]).tool, "run_visible_tests")

    def test_accepts_json_embedded_in_prose(self):
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(
            '我选择读取配置：{"tool": "read_lines", "args": {"path": "config.py"}} 完成'))
        action = policy.next_action([])
        self.assertEqual((action.tool, action.args), ("read_lines", {"path": "config.py"}))

    def test_json_mode_off_omits_response_format(self):
        sent = []

        def transport(payload):
            sent.append(payload)
            return self.reply('{"tool": "run_visible_tests", "args": {}}')

        LLMPolicy(task="t", model="m", transport=transport, json_mode="off").next_action([])
        self.assertNotIn("response_format", sent[0])

    def test_policy_from_env_falls_back_to_legacy_names(self):
        names = ("LLM_API_KEY", "DEEPSEEK_API_KEY", "LLM_MODEL", "DEEPSEEK_MODEL",
                 "LLM_BASE_URL", "DEEPSEEK_BASE_URL", "LLM_JSON_MODE")
        saved = {name: os.environ.get(name) for name in names}
        try:
            for name in names:
                os.environ.pop(name, None)
            os.environ["DEEPSEEK_API_KEY"] = "legacy-key"
            os.environ["DEEPSEEK_MODEL"] = "legacy-model"
            os.environ["DEEPSEEK_BASE_URL"] = "https://example.test/v1"
            with tempfile.TemporaryDirectory() as temp:
                policy = policy_from_env("t", env_path=Path(temp) / "missing.env")
            self.assertEqual(policy.model, "legacy-model")
            self.assertEqual(policy.endpoint, "https://example.test/v1/chat/completions")
            self.assertEqual(policy.max_tokens, 16384)
            self.assertEqual(policy.max_truncated_retries, 1)
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_policy_from_env_honors_max_tokens_override(self):
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "k", "LLM_MODEL": "m"},
                             clear=True), \
             mock.patch("agent_core.llm.load_env"):
            policy = policy_from_env("t", max_tokens=2048)
        self.assertEqual(policy.max_tokens, 2048)

    def test_multiple_actions_uses_first_and_flags_extra(self):
        payloads = []

        def transport(payload):
            payloads.append(payload)
            return self.reply('{"tool": "read_lines", "args": {"path": "cli.py"}}\n'
                              '{"tool": "read_lines", "args": {"path": "config.py"}}')

        policy = LLMPolicy(task="t", model="m", transport=transport)
        action = policy.next_action([])
        self.assertEqual((action.tool, action.args), ("read_lines", {"path": "cli.py"}))
        self.assertEqual(policy.last_usage["extra_actions"], 1)
        history = [{"step": 1, "phase": "", "intent": "",
                    "action": {"tool": "read_lines", "args": {"path": "cli.py"}},
                    "observation": {"ok": True}, "elapsed_ms": 0}]
        policy.next_action(history)
        self.assertIn("我只执行了第一个", payloads[1]["messages"][-1]["content"])

    def test_json_array_uses_first_action(self):
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(
            '[{"tool": "list_files", "args": {}}, {"tool": "run_visible_tests", "args": {}}]'))
        self.assertEqual(policy.next_action([]).tool, "list_files")
        self.assertEqual(policy.last_usage["extra_actions"], 1)

    def test_top_level_args_are_normalized(self):
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(
            '{"tool": "replace_text", "path": "config.py", "old": "a", "new": "b"}'))
        action = policy.next_action([])
        self.assertEqual((action.tool, action.args),
                         ("replace_text", {"path": "config.py", "old": "a", "new": "b"}))

    def test_arguments_json_string_is_parsed(self):
        content = '{"tool": "read_lines", "arguments": "{\\"path\\": \\"config.py\\"}"}'
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(content))
        self.assertEqual(policy.next_action([]).args, {"path": "config.py"})

    def test_explicit_args_win_over_top_level_keys(self):
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: self.reply(
            '{"tool": "read_lines", "args": {"path": "cli.py"}, "path": "ignored.py"}'))
        self.assertEqual(policy.next_action([]).args, {"path": "cli.py"})

    def test_note_is_parsed_without_becoming_args(self):
        reply = self.reply(json.dumps({
            "tool": "finish",
            "args": {"reason": "ok"},
            "note": {"finding": "already fixed", "relevance": "done",
                     "next": "finish"},
        }))
        action = LLMPolicy(task="t", model="m",
                           transport=lambda payload: reply).next_action([])
        self.assertEqual(action.args, {"reason": "ok"})
        self.assertEqual(action.note, {"finding": "already fixed",
                                      "relevance": "done", "next": "finish"})

    def test_note_without_args_does_not_leak_into_args(self):
        reply = self.reply(json.dumps({
            "tool": "finish",
            "note": {"finding": "done", "next": "finish"},
        }))
        action = LLMPolicy(task="t", model="m",
                           transport=lambda payload: reply).next_action([])
        self.assertEqual(action.args, {})
        self.assertEqual(action.note["finding"], "done")

    def test_note_evidence_plan_ready_are_parsed(self):
        reply = self.reply(json.dumps({
            "tool": "finish",
            "args": {"reason": "ready"},
            "note": {
                "finding": "two sites need edits",
                "evidence": [
                    {"path": "a.py", "start": 1, "end": 3},
                    {"path": "bad.py", "start": 0, "end": 2},
                    "not-an-object",
                ],
                "plan": ["edit a.py", {"path": "b.py", "change": "guard"}],
                "ready_to_edit": True,
            },
        }))
        action = LLMPolicy(task="t", model="m",
                           transport=lambda payload: reply).next_action([])
        self.assertEqual(action.note["evidence"],
                         [{"path": "a.py", "start": 1, "end": 3}])
        self.assertEqual(action.note["plan"],
                         ["edit a.py", {"path": "b.py", "change": "guard"}])
        self.assertIs(action.note["ready_to_edit"], True)

    def test_notes_text_keeps_old_evidence_after_history_window(self):
        history = [{
            "step": 1,
            "action": {"tool": "read_lines",
                       "args": {"path": "a.py", "start": 1, "end": 3}},
            "observation": {"ok": True, "tool": "read_lines", "result": {
                "path": "a.py", "start": 1, "end": 3,
                "lines": [
                    {"line": 1, "text": "def f():"},
                    {"line": 2, "text": "    return 1"},
                    {"line": 3, "text": "# end"},
                ],
            }},
        }]
        for step in range(2, 9):
            history.append({
                "step": step,
                "action": {"tool": "search_text",
                           "args": {"query": "q", "path": "."}},
                "observation": {"ok": True, "result": {"matches": [], "total": 0}},
            })
        history.append({
            "step": 9,
            "action": {"tool": "read_lines",
                       "args": {"path": "b.py", "start": 1, "end": 1}},
            "observation": {"ok": True, "result": {
                "path": "b.py", "start": 1, "end": 1,
                "lines": [{"line": 1, "text": "b"}],
            }},
            "note": {
                "finding": "old evidence",
                "evidence": [{"path": "a.py", "start": 1, "end": 3}],
                "plan": ["fix a.py"],
                "ready_to_edit": True,
            },
        })
        content = LLMPolicy(task="t", model="m")._messages(history)[1]["content"]
        self.assertIn("a.py:1-3", content)
        self.assertIn("def f():", content)
        self.assertIn("ready_to_edit=true", content)
        self.assertIn("fix a.py", content)

    def test_notes_text_auto_saves_recent_read_without_evidence(self):
        history = [{
            "step": 1,
            "action": {"tool": "read_lines",
                       "args": {"path": "a.py", "start": 1, "end": 2}},
            "observation": {"ok": True, "result": {
                "path": "a.py", "start": 1, "end": 2,
                "lines": [{"line": 1, "text": "def auto():"},
                          {"line": 2, "text": "    return 2"}],
            }},
        }]
        text = LLMPolicy(task="t", model="m")._notes_text(history)
        self.assertIn("自动保存读取", text)
        self.assertIn("def auto():", text)

    def test_default_notes_limit_is_4000(self):
        self.assertEqual(LLMPolicy(task="t", model="m").notes_limit, 4000)

    def test_invalid_note_is_rejected(self):
        reply = self.reply(json.dumps({"tool": "finish", "args": {"reason": "ok"},
                                       "note": "not an object"}))
        with self.assertRaises(RuntimeError):
            LLMPolicy(task="t", model="m", transport=lambda payload: reply,
                      max_parse_attempts=1).next_action([])

    def test_default_observation_limit_is_12000(self):
        self.assertEqual(LLMPolicy(task="t", model="m").observation_limit, 12000)

    def test_observation_limit_controls_read_lines_window(self):
        observation = {"ok": True, "tool": "read_lines", "result": {
            "path": "a.py", "start": 1, "end": 60, "total_lines": 60,
            "lines": [{"line": i, "text": "x" * 40} for i in range(1, 61)],
        }}
        small = LLMPolicy(task="t", model="m", observation_limit=1200)
        compact = json.loads(small._read_lines_text(observation))["result"]
        self.assertIn("omitted", compact)
        self.assertLess(compact["shown_until"], 60)
        large = LLMPolicy(task="t", model="m", observation_limit=10000)
        full = json.loads(large._read_lines_text(observation))["result"]
        self.assertNotIn("omitted", full)
        self.assertEqual(len(full["lines"]), 60)

    def test_invalid_observation_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            LLMPolicy(task="t", model="m", observation_limit=0)

    def test_persistent_notes_include_model_note(self):
        history = [{
            "step": 2,
            "action": {"tool": "read_lines", "args": {"path": "a.py"}},
            "observation": {"ok": True, "result": {"path": "a.py"}},
            "note": {"finding": "needs edit", "relevance": "same bug",
                     "next": "edit a.py"},
        }]
        text = LLMPolicy(task="t", model="m")._notes_text(history)
        self.assertIn("模型笔记", text)
        self.assertIn("needs edit", text)
        self.assertIn("edit a.py", text)

    def test_prompt_states_args_nesting_with_example(self):
        prompt = LLMPolicy(task="t", model="m").system_prompt()
        self.assertIn('"tool": "replace_text", "args"', prompt)
        self.assertIn("所有参数都放在 args 对象里", prompt)
        self.assertIn("回复以 { 开始、以 } 结束", prompt)
        self.assertIn("traceback 不只是症状入口", prompt)
        self.assertIn("搜索该函数名的所有定义", prompt)
        self.assertIn("同名实现", prompt)
        self.assertIn("note 不是工具参数", prompt)
        self.assertIn("同一文件或相邻模块", prompt)
        self.assertIn("返回结构", prompt)
        self.assertNotIn("DSML", prompt)
        self.assertEqual(LLMPolicy(task="t", model="m").prompt_version, PROMPT_VERSION)

    def test_prompt_states_visible_test_timeout(self):
        prompt = LLMPolicy(task="t", model="m", test_timeout=60).system_prompt()
        self.assertIn("单次测试最多 60 秒", prompt)
        self.assertIn("timeout_seconds 可省略", prompt)
        generic = LLMPolicy(task="t", model="m").system_prompt()
        self.assertIn("单次测试时限由任务协议决定", generic)

    def test_repo_prompt_uses_apply_patch(self):
        prompt = LLMPolicy(task="t", model="m", toolset="repo-v1").system_prompt()
        self.assertIn('"tool": "apply_patch", "args"', prompt)
        self.assertNotIn('"tool": "replace_text"', prompt)

    def test_default_workspace_hint_is_generic(self):
        content = LLMPolicy(task="t", model="m")._messages([])[1]["content"]
        self.assertNotIn("tests/test_visible.py", content)
        self.assertIn("list_files", content)
        self.assertIn("search_text", content)
        self.assertIn("不要假设", content)

    def test_workspace_hint_can_be_overridden(self):
        content = LLMPolicy(task="t", model="m",
                            workspace_hint="CUSTOM_HINT")._messages([])[1]["content"]
        self.assertIn("CUSTOM_HINT", content)
        self.assertNotIn("list_files 查看 tests/", content)

    def test_retry_feedback_asks_for_plain_json_without_parser_details(self):
        sent = []
        replies = iter([self.reply("｜｜DSML｜｜ not json"),
                        self.reply('{"tool": "finish", "args": {"reason": "ok"}}')])

        def transport(payload):
            sent.append(payload)
            return next(replies)

        LLMPolicy(task="t", model="m", transport=transport).next_action([])
        feedback = sent[1]["messages"][-1]["content"]
        self.assertIn("只输出一个 JSON 对象", feedback)
        self.assertNotIn("KeyError", feedback)
        self.assertNotIn("JSONDecodeError", feedback)

    def test_dsml_retry_does_not_consume_parse_attempts(self):
        dsml = "｜｜DSML｜｜ not json"
        replies = iter([self.reply(dsml), self.reply(dsml),
                        self.reply('{"tool": "finish", "args": {}}')])
        policy = LLMPolicy(task="t", model="m", transport=lambda payload: next(replies),
                           max_parse_attempts=2, max_dsml_retries=2)
        self.assertEqual(policy.next_action([]).tool, "finish")
        self.assertEqual(policy.calls, 3)
        self.assertEqual(policy.last_usage["attempts"], 3)
        self.assertEqual(policy.last_usage["parse_attempts"], 0)
        self.assertEqual(policy.last_usage["dsml_retries"], 2)

    def test_dsml_retry_is_capped(self):
        dsml = "｜｜DSML｜｜ not json"
        policy = LLMPolicy(task="t", model="m",
                           transport=lambda payload: self.reply(dsml),
                           max_parse_attempts=2, max_dsml_retries=1)
        with self.assertRaises(RuntimeError):
            policy.next_action([])
        self.assertEqual(policy.calls, 3)
        self.assertEqual(policy.last_usage["parse_attempts"], 2)
        self.assertEqual(policy.last_usage["dsml_retries"], 1)

    def test_parse_attempts_are_configurable(self):
        policy = LLMPolicy(task="t", model="m",
                           transport=lambda payload: self.reply("not json"),
                           max_parse_attempts=1, max_dsml_retries=0)
        with self.assertRaises(RuntimeError):
            policy.next_action([])
        self.assertEqual(policy.calls, 1)

    def test_invalid_retry_config_is_rejected(self):
        with self.assertRaises(ValueError):
            LLMPolicy(task="t", model="m", max_parse_attempts=0)
        with self.assertRaises(ValueError):
            LLMPolicy(task="t", model="m", max_dsml_retries=-1)

    def test_env_loader_does_not_override_existing_values(self):
        saved = {name: os.environ.get(name)
                 for name in ("LLM_MODEL", "LLM_API_KEY")}
        try:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / ".env"
                path.write_text("LLM_MODEL=from_file\nLLM_API_KEY=k\n",
                                encoding="utf-8")
                os.environ["LLM_MODEL"] = "keep"
                os.environ.pop("LLM_API_KEY", None)
                load_env(path)
                self.assertEqual(os.environ["LLM_MODEL"], "keep")
                self.assertEqual(os.environ["LLM_API_KEY"], "k")
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


    def test_persistent_notes_keep_early_search_clue_and_warn_on_repeats(self):
        history = [{
            "step": 1,
            "action": {"tool": "search_text",
                       "args": {"query": "def unparse", "path": "."}},
            "observation": {"ok": True, "tool": "search_text", "result": {
                "matches": [{"path": "sphinx/pycode/ast.py", "line": 61,
                             "text": "def unparse(node: ast.AST) -> str:"}],
                "total": 1, "truncated": False}},
        }]
        for step in range(2, 8):
            history.append({
                "step": step,
                "action": {"tool": "read_lines",
                           "args": {"path": "sphinx/domains/python.py",
                                    "start": 116, "end": 128}},
                "observation": {"ok": True, "tool": "read_lines", "result": {
                    "path": "sphinx/domains/python.py", "start": 116, "end": 128,
                    "total_lines": 200, "truncated": False,
                    "lines": [{"line": 116, "text": "elif isinstance(node, ast.Tuple):"}]}},
            })
        content = LLMPolicy(task="t", model="m")._messages(history)[1]["content"]
        self.assertIn("持久摘要", content)
        self.assertIn("搜索发现但尚未读取/修改", content)
        self.assertIn("sphinx/pycode/ast.py", content)
        self.assertIn("重复读取", content)
        self.assertIn("已读 sphinx/domains/python.py ×6", content)

    def test_read_lines_observation_points_to_the_omitted_range(self):
        policy = LLMPolicy(task="t", model="m", observation_limit=500)
        observation = {
            "ok": True, "tool": "read_lines",
            "result": {"path": "sphinx/domains/python.py", "start": 116, "end": 175,
                       "total_lines": 300, "truncated": False,
                       "lines": [{"line": number, "text": "x" * 80}
                                 for number in range(116, 176)]},
        }
        text = policy._history_text([{"step": 1, "action": {"tool": "read_lines",
                                                           "args": {}},
                                      "observation": observation}])
        self.assertIn("shown_until", text)
        self.assertIn("omitted", text)
        self.assertIn("read_lines(start=", text)
        self.assertLessEqual(len(text), policy.observation_limit + 200)

    def test_test_observation_keeps_status_when_stdout_is_large(self):
        policy = LLMPolicy(task="t", model="m", observation_limit=500)
        observation = {
            "ok": True, "tool": "run_visible_tests",
            "result": {"status": "failed", "passed": 0, "failed": 1,
                       "errors": 0, "skipped": 0, "collected": 1,
                       "returncode": 1, "timed_out": False,
                       "stdout": "x" * 5000},
        }
        text = policy._history_text([{"step": 1, "action": {"tool": "run_visible_tests",
                                                           "args": {}},
                                      "observation": observation}])
        self.assertIn('"status": "failed"', text)
        self.assertIn("stdout_tail", text)
        self.assertLessEqual(len(text), policy.observation_limit + 200)


if __name__ == "__main__":
    unittest.main()
