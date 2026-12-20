# 接口与记录约定（v1）

> 状态：v1 草案 ｜ 记录日期：2026-11-01 ｜ 对应计划：`HJ10_plan_and_tasks.md` 的 C0
>
> **定位**：本文件是 `Action`、工具目录、`trajectory`、`summary` 四份契约的单一来源。代码、prompt、报告、测试、实验分析都以本文件为准；出现分歧时先改本文件，再改代码。

## 0. 为什么要冻结

这三样东西被 5 个模块同时消费：

```text
Action schema    ← prompt（模型按它输出）
                 ← agent.py（解析与执行）
                 ← report（显示）
工具目录          ← prompt（工具说明）
                 ← tools.dispatch（真实现）
                 ← report 标签 + 测试断言
trajectory 字段   ← agent.py（写）
                 ← report（读）
                 ← 实验分析脚本（读）
                 ← test_mvp.py（断言）
```

改一个，五处要同步。两个人各自改，问题不是 merge 冲突（那还是可见的），而是**契约改了一半、另一半没跟上**的无声漂移。

**冻结的含义**：现阶段只有一份定义；任何改动都要有版本号、有同步、有记录。不是永远不能改。

## 1. 版本字段

每次 run 的 `summary.json` 必须记录：

```json
"versions": {"agent": "v1", "action": "v1", "tools": "v1", "prompt": "v13", "trajectory": "v1"},
"agent_version": "v1",
"prompt_version": "v13"
```

规则：

- 兼容性改动（只加可选字段）：版本号不变。
- 破坏性改动（改名、删字段、改语义）：对应版本号 +1，并在 §9 的变更记录里写一行。
- **`prompt` 只要 `SYSTEM_TEMPLATE` 有任何改动（含加例子、改措辞）就 +1**：prompt 是实验条件的一部分，不记录版本就无法归因。
- 报告与实验分析必须能读所有历史版本；这是唯一"永不改变"的要求。

## 2. Action schema v1

### 2.1 形状

```python
@dataclass
class Action:
    tool: str
    args: dict = field(default_factory=dict)
    phase: str = ""     # 可选元数据
    intent: str = ""    # 可选元数据
    note: dict | None = None  # 可选：对上一次 observation 的分析
```

最小合法 Action 只有两个字段：

```json
{"tool": "run_tests", "args": {}}
```

### 2.2 谁填 phase / intent

**v1 决定：模型只输出 `tool`、`args` 与可选的 `note`；`phase` 与 `intent` 由适配器按工具名映射生成。**

理由：

- 少两个输出字段，对 8B 模型意味着更少的格式错误与更低的输出 token 成本。
- 报告仍然能显示"这一步在做什么"，因为映射表由我们控制。

脚本策略（`ScriptedPolicy`）保留自行填写 `phase`/`intent` 的能力，用于教学演示的可读性。

### 2.3 规范化层（必须存在）

模型的原生输出**不得**直接进入控制器。适配器负责归一化：

```text
OpenAI tool_calls:
  {"name": "replace_text", "arguments": "{\"path\": \"config.py\", ...}"}
        │  arguments 是字符串，要 json.loads
        ▼
内部 Action:
  {"tool": "replace_text", "args": {"path": "config.py", ...}, "phase": "...", "intent": ""}

文字协议（本地小模型备用）:
  <tool>replace_text</tool><args>{"path": "config.py"}</args>
        ▼
同样归一化为 Action
```

归一化失败（JSON 坏、工具名不存在、参数类型错）时：**返回一条 `error` observation 让模型自我修正，不要抛异常终止整个 run**。这本身是可观察的行为，应记录进 trajectory。

**多个动作的处理**：协议上要求「一步一个动作」。若模型仍在一则回复里给出多个 JSON（或一个数组），解析器只取**第一个**，并把多出的数量记入 `llm.extra_actions`；下一轮 prompt 会提示「只执行了第一个」。这样一次协议违规不会让整轮 run 报废，同时违规次数仍然可见。

### 2.4 兼容规则

| 改动 | 性质 | 处理 |
| --- | --- | --- |
| 新增可选字段 | 兼容 | 消费者忽略未知字段 |
| `phase`/`intent` 改由模型提供 | 兼容 | 适配器优先用模型值，缺失则映射 |
| `args` 改名 `arguments` | 破坏 | `action: v2`，旧数据读取时映射 |
| 删除字段 | 破坏 | 同上 |

## 3. 工具目录与 toolset（TOOL_SPECS / TOOLSETS）

### 3.1 结构

工具目录是**数据**，不是逻辑。逻辑放各工具的实现里。

```python
# tools/specs.py（当前可先放在 tools.py 顶部）
TOOL_SPECS = {
    "read_file": {
        "args": {"path": "str", "start": "int?", "end": "int?"},
        "doc": "读取 workspace 内文件，可选行区间",
        "mutating": False,
    },
    "replace_text": {
        "args": {"path": "str", "old": "str", "new": "str"},
        "doc": "在文件中做唯一片段替换；old 必须恰好出现一次",
        "mutating": True,
    },
    # ...
}
```

### 3.2 四个消费者必须由当前 toolset 生成

| 消费者 | 内容 | 生成方式 |
| --- | --- | --- |
| prompt 工具表 | 只列启用的工具 | `tool_table(toolset)` |
| dispatch 合法集合 | backend 只接受启用的工具 | `tool_names(toolset)` |
| 报告标签 | 中文名称 | `tool_labels(toolset)` |
| 测试 | 三处集合一致 | 见 §8 |

**禁止手写 prompt 里的工具表**——那是"加了工具但模型不知道"的主要来源。

### 3.3 toy-v2（教学用，5 个）

| 工具 | 参数 | 说明 | 只读 |
| --- | --- | --- | --- |
| `list_files` | `path, limit` | 列出目录下的文件 | ✓ |
| `read_lines` | `path, start, end` | 读取行区间 | ✓ |
| `replace_text` | `path, old, new` | 唯一片段替换；tests 只读，语法错误不写入 | |
| `run_visible_tests` | `paths, timeout_seconds` | 运行指定 pytest 目标（timeout 可省略，超过任务协议上限时按上限执行） | |
| `finish` | `reason` | 冻结并导出补丁，判定交给评测 | |

### 3.4 repo toolsets（真实仓库）

`repo-v1` 保留 6 个基础工具：`list_files`、`search_text`、`read_lines`、`apply_patch`、`run_visible_tests`、`finish`。

`repo-v2` 是 Sphinx 的预设工具集，在 `repo-v1` 基础上增加：

| 工具 | 说明 |
| --- | --- |
| `search_regex` | 正则按行搜索 |
| `map_repository` | AST 顶层函数/类地图 |
| `find_symbol` | 符号定义与文本引用 |
| `replace_text` | 唯一片段替换 |
| `create_file` | 新建文件（`.py` 语法检查） |
| `edit_lines` | 按行区间替换/删除（`.py` 语法检查） |
| `revert_file` | 回退到 baseline |
| `show_diff` | 查看相对基线的 diff（会 stage） |

实验性的 `repo-v3`（`repo-v2` + `run_scratch_tests`）已停用、未注册到 `TOOLSETS`；`run_scratch_tests` 的 spec／handler 作为休眠代码保留供日后实验，不会出现在常规 run 的 prompt 或可选工具中。`repo_split` 任务使用 `repo-v2`。

`tools/handlers.py` 是这些动作的唯一实现；`LocalEnvironment + Session` 负责执行、可见性与冻结。旧 `runtime/backends/repo.py` 已删除。

### 3.5 TOOLSETS 注册表

`tools/toolsets.py` 是「每次 run 可用哪些工具」的唯一来源：

```python
TOOLSETS = {
    "toy-v2":  {"tools": (...5 个...)},
    "repo-v1": {"tools": (...6 个...)},
    "repo-v2": {"tools": (...14 个...)},
    # repo-v3 (repo-v2 + run_scratch_tests) is disabled and not registered.
}
```

Sphinx 与 repo_split 预设均为 `repo-v2`；CLI/Web 仍可显式选择其他 toolset。

规则：

- toolset 只决定工具名；环境由 runner 选择（`local` / `docker`）。
- 工具必须先出现在 `TOOL_SPECS`，否则 `get_toolset()` 直接拒绝。
- 每次 run 的 `summary` 记录 `toolset`、`tools_enabled` 與 `tool_versions`（啟用工具的版本快照）。
- 新增工具 = 加 spec、加 handler、把名字加进对应 toolset。

## 4. 两人协作规则

### 4.1 单写者

**同一时间只有一个人改工具目录与 `tools.py`。** 另一人通过 issue 或 PR 描述需求，由单写者排进版本，不直接改。

### 4.2 变更窗口

跑对照实验期间工具目录冻结。新需求记下来，等一轮结束再升版本。这与"固定模型与预算"是同一种纪律。

### 4.3 结构上减少冲突

- 工具实现拆成独立文件（`tools/bash.py` 等），目录集中在 `TOOL_SPECS`；
- 每人只新增自己的工具文件与测试，不动别人的行；
- 合并前跑 §8 的守门测试。

### 4.4 分工

```text
A：tools 目录 / prompt / 适配器   ← 工具契约的唯一写者
B：数据集 / Docker / harness      ← 不碰 agent 工具
共同：本文件（改动走 PR）
```

## 5. trajectory schema v1

每一行一个事件，追加写入 `trajectory.jsonl`。

### 5.1 必填字段

```json
{"step": 1,
 "phase": "认识仓库",
 "intent": "先找到生产文件、测试和主要函数。",
 "action": {"tool": "map_repository", "args": {}},
 "observation": {"files": []},
 "elapsed_ms": 12}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `step` | int | 从 1 开始 |
| `phase` | str | 阶段名（可由映射生成，可为空串） |
| `intent` | str | 意图说明（可为空串） |
| `action` | object | 必须含 `tool` 与 `args` |
| `observation` | object | 工具返回值；错误时含 `error` |
| `elapsed_ms` | int | 墙钟耗时 |

### 5.2 可选字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `llm` | object | `{model, prompt_tokens, completion_tokens, cost_usd, attempts, last_error, extra_actions}`；`attempts` 含重试次数，`last_error` 为最后一次解析失败原因（无失败则为 null），`extra_actions` 为同一回复里被忽略的多余动作数 |
| `note` | object/null | 模型对上一步 observation 的结构化分析：`{about_step, finding, relevance, next, evidence, plan, ready_to_edit}`；`evidence` 为 `{path,start,end}` 列表；没有则为 null |

### 5.3 兼容规则

- **只允许加可选字段**，不得改必填字段名或删字段。
- 新字段必须能缺失，读取方要给默认值。
- 旧文件必须保持可读——分析脚本与报告都要容忍 v1 记录。
- `observation` 的结构由各工具决定，**不冻结**；只有 `error` 键的语义固定（存在即失败）。

### 5.4 LLM 调用日志（可选）

模型运行时默认写 `llm_calls.jsonl`，**每次 API 调用一行**（含重试与失败），用于复盘「模型看到什么、回了什么」。`--no-llm-log` 可关闭。

```json
{"step": 6, "attempt": 1, "model": "deepseek-flash",
 "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
 "raw_content": "好的，我先看 config.py …",
 "usage": {"prompt_tokens": 1400, "completion_tokens": 400},
 "error": "JSONDecodeError: Expecting value: line 1 column 1 (char 0)",
 "elapsed_ms": 3200}
```

| 字段 | 说明 |
| --- | --- |
| `step` | 对应的轨迹步号（同一步的重试序号相同） |
| `attempt` | 该步第几次尝试 |
| `messages` | 本次实际送出的完整消息（system + user） |
| `raw_content` | 模型原始输出；失败时为原始文本，成功时为 JSON 文本 |
| `error` | 解析失败原因；成功为 null |
| `elapsed_ms` | 本次调用墙钟耗时 |

该文件不进入报告与 summary 的评测，只用于调试、重试归因与案例附录。文件较大时用 `--no-llm-log` 关闭。

## 6. summary schema v1

在现有字段基础上扩展，必填：

```json
{"run_id": "...", "instance_id": "...", "model": "...", "max_steps": 60,
 "max_actions": 60, "max_tokens": 16384, "test_timeout_seconds": 60,
 "wall_time_seconds": 600,
 "versions": {"agent": "v1", "action": "v1", "tools": "v1", "prompt": "v13", "trajectory": "v1"},
 "agent_version": "v1", "prompt_version": "v13",
 "toolset": "toy-v2", "tools_enabled": ["list_files", "..."],
 "tool_versions": {"list_files": 0, "read_lines": 0, "finish": 0},
 "context_policy": {"max_history": 6, "observation_limit": 12000,
                    "notes_limit": 4000, "read_repeat_warning": 5,
                    "stale_edit_steps": 10},
 "retry_policy": {"max_parse_attempts": 2, "max_dsml_retries": 2,
                  "max_truncated_retries": 1},
 "status": "...", "stop_reason": "...", "steps": 17,
 "model_calls": 0, "tokens": {"prompt": 0, "completion": 0}, "cost_usd": 0.0,
 "elapsed_seconds": 0.0, "test_calls": 3,
 "evaluation": {"resolved": false, "status": "completed", "execution_valid": true,
                "metrics": {"fail_to_pass": {"label": "F2P", "passed": 0, "total": 2, "failed": 2},
                            "pass_to_pass": {"label": "P2P", "passed": 49, "total": 49, "failed": 0}},
                "new_regressions": [], "errors": [], "cases": [], "details": {}},
 "failure_category": "requirement_failed"}
```

### 6.1 评估结果（canonical envelope）

所有 Task 的 `evaluate()` 回传同一个顶层形状（`contracts/evaluation.py`）：

| 字段 | 说明 |
| --- | --- |
| `resolved` | 任务是否通过；报告只看这个字段 |
| `status` | `completed`／`evaluation_error`／`not_run` 等 |
| `execution_valid` | 评测执行是否有效（不是环境故障） |
| `metrics` | 命名指标；每个含 `label`／`passed`／`total`／`failed`／可选 `status` |
| `new_regressions` | 新增回归清单 |
| `errors` | 评测错误或验证错误 |
| `cases` | 逐项测试结果（可选） |
| `details` | 任务专属原始 payload；报告不解析这里的内容 |

toy 把 `requirements` / `regressions` / `baseline_regressions` 映射成
`fail_to_pass` / `pass_to_pass` / `baseline`；Sphinx 把 `grading.f2p_*` /
`p2p_*` 映射成同样两个指标。未来新增 SWE-bench 样例如沿用同一 evaluator，
不需要增加新的顶层字段；instance 差异放进 `details`。

`failure_category` 取值：

`requirement_failed` ｜ `regression` ｜ `tool_or_policy_error` ｜ `budget_exhausted` ｜ `environment_error`

教学 MVP 阶段 `instance_id` 可为空、`resolved` 可为 `false`。

## 7. 破坏性变更检查清单

以 `replace_text → edit` 为例：

- [ ] 更新 `TOOL_SPECS`（新增 `edit`，备注旧名）
- [ ] 在归一化层加旧名映射：`replace_text → edit`（保证旧 prompt／旧轨迹仍可执行／可读）
- [ ] 更新 prompt 工具表（若为生成式，无需手改，但要重跑生成）
- [ ] 更新报告标签映射
- [ ] 更新测试断言的工具名
- [ ] 升 `tools` 版本号，并在 §9 记录
- [ ] 用一条旧 trajectory 验证仍可渲染
- [ ] 用一条新 run 验证 `edit` 可被调用

## 8. 守门测试

至少三条，放 `mvp/tests/`：

```python
# 1) trajectory 结构
REQUIRED = {"step", "phase", "intent", "action", "observation", "elapsed_ms"}

def test_trajectory_events_have_required_fields(events):
    for event in events:
        assert REQUIRED <= set(event)
        assert {"tool", "args"} <= set(event["action"])

# 2) 工具集合三处一致
def test_tool_catalog_matches_dispatch_and_prompt(tools, prompt_text, report_module):
    assert set(TOOL_SPECS) == set(tools.allowed_tools)
    assert set(TOOL_SPECS) == report_module.labels().keys()
    assert all(name in prompt_text for name in TOOL_SPECS)

# 3) 归一化失败不中断 run
def test_bad_tool_call_becomes_error_observation(adapter):
    action = adapter.normalize({"name": "nope", "arguments": "{}"})
    assert action is None or action.tool == "nope"  # 由控制器转成 error observation
```

测试 2 是防漂移的核心：它保证"加了工具但 prompt／报告没跟上"无法通过 CI。

以上三条已于 2026-11-01 落地：`mvp/tests/test_mvp.py` 的 `TestInterfaceContract`（共 4 条，含版本字段校验）。

## 9. 变更记录

| 日期 | 版本 | 变更 | 影响 |
| --- | --- | --- | --- |
| 2026-11-01 | v1 | 初稿：Action、工具目录、trajectory、summary 四份契约；确定模型只输出 tool/args | 建立基线 |
| 2026-11-01 | v1 | 落地：`TOOL_SPECS`、`tool_labels()`、`tool_table()`；报告标签与 `dispatch` 改为由目录派生；`summary` 增加 `versions`；守门测试 4 条 | 行为不变，契约可执行 |
| 2026-11-02 | v1 | `llm` 字段增加 `attempts`、`last_error`，用于定位重试原因 | 兼容（只加可选字段） |
| 2026-11-02 | v1 | 新增可选文件 `llm_calls.jsonl`：每次 API 调用的 messages / raw_content / error | 兼容（新文件，默认开启） |
| 2026-11-02 | v1 | 协议明确「一步一个动作」；解析器对多动作/数组取第一个，记入 `llm.extra_actions` | 兼容（多一个字段） |
| 2026-11-03 | v1 | `prompt` 升到 v2：规则 4 明确「参数放 args」并加正反例；`summary.versions.prompt` 改为读取 `PROMPT_VERSION` | 兼容（仅版本值变化） |
| 2026-11-17 | v1 | 新增 toolset 层：`tools/toolsets.py` 决定每次 run 可用的工具与 backend；`prompt` 升 v3（工具表由 toolset 生成）；`summary` 增加 `toolset` / `tools_enabled` | 兼容（新增字段） |
| 2026-11-22 | v1 | `prompt` 升 v4：toy 改用 `toy-v2` 工具表（`list_files`/`read_lines`/`apply_patch`/`run_visible_tests`/`finish`），提示词范例与规则同步；toolset 移除 `backend` 字段 | 兼容（版本值与 toolset 名称变化） |
| 2026-11-23 | v1 | `prompt` 升 v5：toy-v2 改用 `replace_text`（`apply_patch` 只留 repo/Sphinx）；提示词依 toolset 给对应编辑范例；`apply_patch`/`replace_text` 之外的工具面不变 | 兼容（版本值与 toy 工具集变化） |
| 2026-11-25 | v1 | `prompt` 升 v7：移除 `tests/test_visible.py` 的任務耦合，改為通用 workspace hint（先 list_files/search_text 找測試）；`summary` 增加 `prompt_version`，web 歷史記錄保存並顯示 | 兼容（新增欄位；prompt 行為改變） |
| 2026-11-25 | v1 | 解析重試可配置：`max_parse_attempts` / `max_dsml_retries`；DSML 失敗不佔正常解析次數，但仍計入 API/token/cost；`summary` 增加 `retry_policy` | 兼容（新增設定與欄位） |
| 2026-11-25 | v1 | 新增 canonical evaluation envelope：`resolved`／`status`／`execution_valid`／`metrics`／`new_regressions`／`errors`／`cases`／`details`；toy 与 Sphinx 各自映射，报告不再依赖任务专属字段 | 评测消费者需改读 `metrics`；旧结果仍在 `details` |
| 2026-11-26 | v1 | `max_actions` 成为 run 参数与 web 表单栏位（默认 60）；`run.py` 将它覆盖进 `task.protocol` 并在 summary 记录实际值；CLI 增加 `--max-actions` | 兼容（新增参数与 summary 字段） |
| 2026-11-26 | v1 | `prompt` 升 v8：加入持久运行摘要、重复读取/久未修改警告、read_lines 与测试 observation 的摘要化；`max_history`／`observation_limit`／`notes_limit`／loop guard 可通过 `LLM_*` 环境变量调整 | 兼容（prompt 行为与 context 設定改變） |
| 2026-11-26 | v1 | 新增 `agent_core.AGENT_VERSION`（v1）；`summary.versions.agent`、`summary.agent_version` 与 web 历史表记录并显示 agent 版本；`summary.context_policy` 记录 context 参数 | 兼容（新增欄位） |
| 2026-11-26 | v1 | `prompt` 升 v9：加入「traceback 只是症状入口」规则，要求修改函数前用 `find_symbol` / `search_text` 检查同名或同模式实现 | 兼容（prompt 行为改变） |
| 2026-11-26 | v1 | `prompt` 升 v10：action 可带可选 `note`（finding/relevance/next），read_lines 后下一次回复必须写 note；Agent 将 note 写入 trajectory，报告每步显示 | 兼容（新增可选 action 欄位与报告区块） |
| 2026-11-26 | v1 | `prompt` 升 v11：修改前先找同一文件或相邻模块中功能类似的既有实现，对齐其返回结构、拆分粒度与错误处理方式，不要只比较最终输出文字 | 兼容（prompt 行为改变） |
| 2026-11-26 | v1 | 默认 `max_steps` 改为 60（Agent / ToyTask / SphinxTask / Web / CLI）；默认 `observation_limit` 改为 12000（LLMPolicy / `.env.example` / Web 表单） | 兼容（默认值改变） |
| 2026-11-28 | v1 | `run`、CLI 与 Web 新增 `wall_time_seconds`；Web 预填 600 秒并显示 elapsed/wall，SampleTask 默认 600，`summary.json` 记录实际值 | 兼容（新增参数与 summary 字段） |
| 2026-11-28 | v1 | Web/CLI 新增 `max_tokens`（默认 16384，含推理 token）；`summary.json` 记录实际值；输出被截断时以双倍上限重试一次，`llm_calls.jsonl` 记录 `finish_reason` 与 `truncated` | 兼容（新增参数与日志字段） |
| 2026-11-26 | v1 | `prompt` 升 v12：从 traceback 抽取函数名并搜索其所有定义，再用错误 pattern 补充；不要只搜外层函数名或错误 pattern | 兼容（prompt 行为改变） |
| 2026-11-28 | v1 | `prompt` 升 v13：SYSTEM_TEMPLATE 说明可见测试单次时限（来自 task protocol）；`run_visible_tests` 的 `timeout_seconds` 可省略、超过上限按上限执行，结果记录实际秒数；所有 task 的 `test_timeout_seconds` 改由环境变量 `TEST_TIMEOUT_SECONDS`（默认 60）提供，`Session` 缺省值也用它，`summary.json` 记录实际值；Web 不暴露该参数 | 兼容（prompt 与工具行为改变，tool version 0→1） |
| 2026-12-14 | v1 | Notes v2：note 新增可选 `evidence`（path/start/end）、`plan`、`ready_to_edit`；持久摘要会从完整 history 解析 evidence 并保留精确代码片段，`max_history` 维持 6；不加入强制 edit gate（prompt 維持 v13，`notes_limit` 維持 4000） | 兼容（新增可选 action 欄位） |
| 2026-12-14 | v1 | `run_visible_tests` 版本 6→7（合併 hxy v6 的 failure diagnostics）：区分 JUnit `pytest.xfail` 与真正 `skipped`，结果新增 `xfailed`；XFAIL 不再让 suite 变成 skipped | 兼容（新增 `xfailed` 统计與工具版本） |
| 2026-12-15 | v1 | 新增 `repo-v3` toolset（repo-v2 + `run_scratch_tests` v0）与 scratch test 工具；repo_split 默认改为 repo-v3；phased workflow 允许 repo-v2 或 repo-v3（2026-12-20 起停用 `repo-v3`，repo_split 默认回到 repo-v2） | 兼容（新增工具与 toolset；新工具 version 0） |
| 2026-12-20 | v1 | 合併 `origin/hxy`（phased v27、`PHASED_PROMPT_VERSION` v35）：baseline `PROMPT_VERSION` 維持 v13，scratch test 不加 prompt 規則；`repo-v3`／`run_scratch_tests` 保留為休眠代碼但不註冊、`repo_split` 預設 `repo-v2`；`notes_limit` 維持 4000 | 兼容（合併後版本） |

## 10. 常见事故（本文件要防的东西）

| 事故 | 症状 | 防线 |
| --- | --- | --- |
| 模型输出不存在的工具 | `Unknown tool`，整轮失败 | 归一化前置校验 + prompt 由目录生成 |
| 加了工具但 prompt 没更新 | 模型永远不调用新工具 | 守门测试 2 |
| 改名未同步报告 | 报告显示"未记录操作" | 破坏性变更清单 |
| trajectory 字段各写一套 | 分析脚本 KeyError 或静默算 0 | §5 必填字段 + 测试 1 |
| 模型原生 `tool_calls` 漏进控制器 | 到处 `arguments` 字符串解析 | 强制归一化层（§2.3） |
