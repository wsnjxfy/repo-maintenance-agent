# HJ10 專案總覽

> 專案：**面向小型開源代碼模型的代碼倉庫維護智能體**  
> 課程：CUHK AIMS5701  
> 團隊：`charles`、`hxy`  
> 文檔日期：2026-12-16  
> 範圍：目前本機 repo、`repo_split` 的 12 題 SWE-bench Verified 子集，以及截至目前的 baseline / phased / Notes v2 實驗。

---

## 0. 一分鐘摘要

這個專案要回答的問題是：

> 在**固定模型、固定預算**下，agent scaffold（工具、上下文管理、phase control、自我驗證、測試回饋）是否能讓小型開源 coding model 更好地維護真實倉庫？

目前的實作與實驗進展：

- 使用 DeepSeek Flash 作為階段模型；最終目標是本地 **Qwen3-8B**。
- 建立 12 題、repo-disjoint 的 SWE-bench Verified 子集：**8 dev + 4 test**。
- Agent 以 JSON action 呼叫工具，工具包含讀寫、搜尋、測試、diff 與 scratch test。
- 新增 **Notes v2**：持久保存 evidence、patch plan、ready_to_edit，避免 `max_history=6` 造成反覆重讀。
- 合併 hxy 的 **phased v4 scaffold**，並在 Web UI 加入開關。
- 新增 **repo-v3** 與 **`run_scratch_tests`**，讓模型可以根據 issue 自己寫 pytest 驗證。
- Prompt 升到 **v15**：只有工具表包含 `run_scratch_tests` 時，才要求 finish 前執行 issue-derived scratch test。

目前最重要的結論：

- Flask、pytest、Sphinx、Django 已能正式跑 evaluation；Django 在修好 prepare timeout 後 5/5 resolved。
- Requests 的 F2P 已能通過，但 Windows baseline 讓 P2P 上限固定為 83/84。
- Pylint、scikit-learn 的 evaluation 目前仍被 label/collection 卡住。
- Test split 的 4 題目前都還不能安全使用（native crash、label、skip、Tk 等）。
- Sympy 已能用 reference patch 2/2 + 93/93；LLM 仍 0/11。Notes v2 + phased 成功讓第一次 edit 提前到 step 11–17，但 patch 仍只修 `issubset.py`，沒有修 `relational.py` / `Eq`。
- **目前 repo-v3 + prompt v15 尚未有新的真題 LLM 結果**；截至本文，最新的 3 次 Sympy run 是 prompt v14 + phased + 已修 XFAIL 的結果。

---

# 1. Project 目標

## 1.1 研究問題

核心問題：

> **在模型與總預算固定的條件下，不同的 agent scaffold 對 repository maintenance 成功率的影響是什麼？**

具體是比較：

- 單一 agent 的 baseline loop
- 有 phase controller 的 hxy phased scaffold
- 有持久 notes/evidence 的 Notes v2
- 有自我測試工具 `run_scratch_tests` 的 scaffold
- 這些元件在不同 repo / issue 類型上的效果

## 1.2 固定條件

研究上要求盡量固定：

- 同一個模型
- 同一個 prompt 版本
- 同一個 toolset
- 同一個 action / step / time / token budget
- 同一批 task 與同一批 hidden F2P/P2P labels

目前階段模型為 DeepSeek Flash；之後要轉移到本地 Qwen3-8B。

## 1.3 任務範圍

- 使用 SWE-bench Verified 的 12 個 Python repo。
- 每個 repo 選一個 instance，避免同一 repo 的重複性。
- 分成 8 個 dev、4 個 test。
- 所有題目的 hidden `test.patch`、`FAIL_TO_PASS`、`PASS_TO_PASS` 都保存在 control-only 資料中，agent 解題時看不到。

## 1.4 目前的研究貢獻方向

1. **Scaffold ablation**：baseline vs phased vs Notes v2 vs scratch test tool。
2. **Failure taxonomy**：把失敗分成 infra、evaluation、no-edit、incomplete patch、regression、budget 等。
3. **Small-model transfer**：在 Qwen3-8B 上重複固定條件實驗。
4. **Evaluation validity**：先確保每個 task 的 evaluation 真的可跑，再談 scaffold 差異。

---

# 2. 目前 Agent Flow、Tools 與 Scaffold

## 2.1 高層流程

```text
Task / issue + repo snapshot
        │
        ▼
run.py
  ├─ LocalEnvironment / workspace / visibility
  ├─ Session（工具執行、action budget、protected paths）
  ├─ Policy（DeepSeek Flash LLMPolicy，JSON action）
  ├─ Agent loop
  │    ├─ LLMPolicy.next_action(history)
  │    ├─ tool dispatch
  │    ├─ observation / trajectory.jsonl
  │    └─ finish → final.patch
  └─ summary.json / report.html
        │
        ▼
Evaluation（agent 結束後）
  ├─ 候選 patch
  ├─ 官方 test.patch
  ├─ frozen F2P / P2P labels
  └─ worker.py / local adapter
```

重點：

- Agent 的 workspace 是 baseline snapshot。
- Visible tests 是 repo base commit 的公開測試。
- Hidden tests 只在 evaluation 階段套用。
- `official_harness=false`：目前使用項目本地 adapter，不是完整 SWE-bench Docker harness。

## 2.2 Action protocol

模型一次回覆一個 JSON action：

```json
{
  "tool": "read_lines",
  "args": {"path": "sympy/sets/sets.py", "start": 692, "end": 830},
  "note": {
    "finding": "ProductSet 沒有 _eval_is_subset",
    "relevance": "與 b.is_subset(c) 回傳 None 有關",
    "next": "檢查 relational._eval_simplify",
    "evidence": [{"path": "sympy/sets/sets.py", "start": 692, "end": 830}],
    "plan": ["在 issubset.py 加 handler", "檢查 relational.py"],
    "ready_to_edit": true
  }
}
```

- `tool` / `args` 是主要動作。
- `note` 是持久分析記錄，不是工具參數。
- `finish` 會讓 backend 凍結 patch；最終判定仍由 hidden evaluation 決定。

## 2.3 工具目錄

### 共用工具

| 工具 | 用途 |
|---|---|
| `list_files` | 列出檔案 |
| `search_text` | 文字搜尋 |
| `search_regex` | 正則搜尋 |
| `read_lines` | 讀取行區間 |
| `map_repository` | AST 地圖 |
| `find_symbol` | 符號定義/引用 |
| `apply_patch` | 套用 diff |
| `replace_text` | 唯一文字替換 |
| `create_file` | 建立檔案 |
| `edit_lines` | 行區間編輯 |
| `revert_file` | 回退 baseline |
| `show_diff` | 查看相對 baseline 的 diff |
| `run_visible_tests` | 執行 repo 公開 pytest target |
| `run_scratch_tests` | 在 scratch 執行模型提供的 pytest code |
| `finish` | 要求結束並凍結 patch |

### Toolsets

| Toolset | 工具數 | 用途 |
|---|---:|---|
| `toy-v2` | 5 | 教學 toy 測試 |
| `repo-v1` | 6 | 最基礎 repo 工具 |
| `repo-v2` | 14 | hxy phased 與歷史對照 |
| **`repo-v3`** | **15** | **repo-v2 + `run_scratch_tests`，repo_split 預設** |
| `repo-edit` | — | 排除 `executes_code` 工具，靜態/隔離模式 |

目前：

- `repo_split` 預設 toolset = **`repo-v3`**。
- `repo-v2` 保持不變，供 hxy 目前已報告的實驗對照。
- `repo-edit` 仍由 repo-v2 排除 executions code 工具而來。

## 2.4 工具版本與順序

- `run_visible_tests`：version **3**（區分 JUnit `pytest.xfail` 與真正 skip，回傳 `xfailed`）。
- `run_scratch_tests`：version **0**（新工具依 `notes/tool-versioning.md` 從 0 開始）。
- `repo-v3` 是新的 toolset 名稱，不是 per-tool version。

## 2.5 Notes v2

Prompt 版本：**v15**。

`_notes_text()` 會從**完整 history**產生持久摘要，不受最近 6 步窗口限制。包含：

- 讀過哪些檔、次數、行區間
- 修改過哪些檔
- visible tests 結果
- 最近搜尋、未讀檔案
- 模型 note 的 `finding` / `relevance` / `next`
- patch plan、`ready_to_edit`
- **精確 code evidence**：model 在 note 中引用 `evidence` 的 path/start/end，系統會從 history 還原原文
- 若沒有 evidence 引用，會自動保存最近讀取的前兩個檔案片段

Context 設定：

```json
{
  "max_history": 6,
  "observation_limit": 12000,
  "notes_limit": 8000,
  "read_repeat_warning": 5,
  "stale_edit_steps": 10
}
```

重要限制：

- `max_history` 仍是 **6**。
- 沒有強制 edit gate（hard edit trigger 未實作）。
- 「最後 20% action 只能 edit/test」目前**未實作**。
- Notes v2 的工作是把精確 code 留住，不是強迫模型 edit。

## 2.6 Baseline 與 hxy phased scaffold

### Baseline

- 單一 agent loop。
- 沒有 phase controller。
- 模型自由使用 read/search/edit/test。
- 只有 loop warnings 與 budget 限制。

### Phased v4（hxy，opt-in）

主要階段：

```text
locate → edit → verify → repair → retest → done
```

重要限制：

- `LOCATE_ACTIONS = 12`
- `LOCATE_TOKENS = 100000`
- `FOCUSED_READS = 2`
- 保留 `VERIFY_ACTIONS = 6`、`VERIFY_STEPS = 6`、`VERIFY_TOKENS = 60000`
- target fallback / unique test path correction
- repair 階段有有限 inspection 額度
- 真正 source change 後，以同 target、同 timeout retest
- Pylint visible tests 在 disposable copy 執行
- 需要 `llm` policy 與 repo-v2 或 repo-v3

### Notes v2 / Prompt v15

- Prompt v15 在 **工具表包含 `run_scratch_tests`** 時，追加規則 9：
  - finish 前針對 issue 中每個明確錯誤/traceback/行為執行最小 scratch test
  - 測試要有可觀察行為的 assertion
  - test 失敗先修正
  - 無法覆蓋的 symptom 要在 note 的 plan/finding 說明
  - 不把 broad visible pass 當 hidden acceptance
- repo-v2 沒有 `run_scratch_tests`，因此不會看到這段規則。
- 這是 prompt 層級要求，不是 controller hard gate。

## 2.7 Web 介面

- `使用 hxy phased scaffold` checkbox：預設**關閉**。
- 勾選後：
  - policy 自動切到 `llm`
  - toolset 優先切到 `repo-v3`（也可用 repo-v2）
  - 必要工具缺失時阻止啟動
- `/api/runs` 接受 `workflow`，預設 `baseline`。
- `/api/runs` 對 phased 驗證：
  - policy 必須是 `llm`
  - toolset 必須是 repo-v2 或 repo-v3
  - 需要 `read_lines`、`run_visible_tests`、`finish` 與至少一個編輯工具
  - `_launch()` 會傳 `--workflow phased`
- 目前 Web UI 有 `Run all dev`、`Run all test`；之前的 `Run all test (temp)` 已移除。
- 目前只在 CLI 能明確使用 `--workflow phased`；Web 已加入對應開關。

## 2.8 `run_scratch_tests`

模型可以傳入：

```json
{
  "code": "def test_issue():\n    assert ...",
  "timeout_seconds": 60
}
```

行為：

- 在任務的 `scratch/scratch-tests/` 寫入測試檔
- 使用 task runtime 的 Python / pytest 執行
- 回傳 `status`、`passed`、`failed`、`errors`、`skipped`、`xfailed`
- 測試檔不進入 workspace、不進入 final.patch
- 不影響 hidden evaluator 的 `test.patch`
- 測試 code 仍與 visible tests 一樣有 workspace 讀取能力；不是完整 sandbox

## 2.9 Evaluation 流程

Agent 結束後：

1. 建立獨立 evaluation workspace。
2. 套用候選 patch。
3. 套用官方 `test.patch`。
4. worker 執行 frozen `FAIL_TO_PASS` / `PASS_TO_PASS` labels。
5. 產生 `evaluation.json`、`summary.json`。

注意：

- 官方 test patch 和 hidden labels 不在 agent workspace。
- Visible tests 通過不等於 hidden F2P 通過。
- 目前本地 adapter 不是官方 SWE-bench Docker harness。
- 若測試拋例外，worker 可能回報 `evaluation_error`，使 F2P/P2P 變 unknown；這與 patch 語義失敗要分開看。

---

# 3. 測試樣例

## 3.1 12 題 repo-disjoint 子集

來源：SWE-bench Verified。每個 repo 選一個 instance。

| Split | Task ID | Repo | Source file 類型 |
|---|---|---|---|
| dev | `dev-flask-5014` | `pallets/flask` | single |
| dev | `dev-requests-2931` | `psf/requests` | single |
| dev | `dev-pytest-5631` | `pytest-dev/pytest` | single |
| dev | `dev-pylint-7080` | `pylint-dev/pylint` | multi |
| dev | `dev-sphinx-10673` | `sphinx-doc/sphinx` | multi |
| dev | `dev-sympy-20438` | `sympy/sympy` | multi |
| dev | `dev-django-12155` | `django/django` | multi |
| dev | `dev-scikit-learn-25102` | `scikit-learn/scikit-learn` | multi |
| test | `test-astropy-13033` | `astropy/astropy` | single |
| test | `test-matplotlib-20859` | `matplotlib/matplotlib` | single |
| test | `test-xarray-6938` | `pydata/xarray` | multi |
| test | `test-seaborn-3187` | `mwaskom/seaborn` | multi |

## 3.2 Visible vs hidden tests

| 類型 | 內容 | Agent 看得到？ |
|---|---|---|
| Repo visible tests | repo base commit 自帶的測試，例如 `sympy/sets/tests/test_sets.py` | ✅ |
| Hidden evaluation tests | 官方 `test.patch` 加入的測試，例如 `test_Eq`、`test_issue_19378` | ❌ |
| F2P labels | hidden `FAIL_TO_PASS` | ❌ |
| P2P labels | hidden `PASS_TO_PASS` | ❌ |

重要例子：

- `test_sets.py` 在 agent 環境有 99 tests：95 passed、4 xfailed。
- 這 4 個是 SymPy 上游 `@XFAIL` 的預期失敗：
  - `test_Complement_as_relational_fail`
  - `test_image_Intersection`
  - `test_union_boundary_of_joining_sets`
  - `test_issue_16878b`
- 它們不是環境錯誤，也不是本次 patch 造成。
- `test_sets.py` 不包含真正驗收 issue 的 hidden `test_Eq` / `test_issue_19378`。

## 3.3 Data 與 runtime

- Data pack：`data/repo-split-15-20261128/`
- 每題有 independent runtime：`runtime/<instance_id>/`
- 所有 runtime 都有 `runtime-proof.json`、`.venv`、`requirements.txt`。
- `none` / `reference` / `llm` policies 可用。
- 原始 reference patch、test patch、labels 在 `control-only/`。

## 3.4 目前 8 個 dev 的可用性

| Task | Evaluation | Latest LLM / Reference | 目前判定 |
|---|---|---|---|
| `dev-flask-5014` | completed | LLM 多次 resolved（1/1 + 59/59） | ✅ 可用 |
| `dev-pytest-5631` | completed | LLM 多次 resolved（1/1 + 15/15） | ✅ 可用 |
| `dev-sphinx-10673` | completed | LLM 2/5 resolved（1/1 + 9/9） | ✅ 可用，agent 不穩 |
| `dev-django-12155` | completed | reference 1/1 + 6/6；LLM 5/5 resolved | ✅ 可用 |
| `dev-requests-2931` | completed | 8 個新 run 全部 F2P 1/1、P2P 83/84 | ⚠️ 可評測，但 Windows baseline 使 resolved 不可能 |
| `dev-sympy-20438` | completed | reference 2/2 + 93/93；LLM 0/11 | ⚠️ 可評測，但 LLM 仍失敗 |
| `dev-pylint-7080` | evaluation_error | `py` 已修復，但 P2P label `test_stdin[/mymodule.py]` 無法唯一選取 | ❌ 目前不可用 |
| `dev-scikit-learn-25102` | evaluation_error | `test_output_dataframe` collection/label 問題 | ❌ 目前不可用 |

## 3.5 Test split 4 題

| Task | Reference / Evaluation | 主要問題 |
|---|---|---|
| `test-astropy-13033` | evaluation_error | native process crash：returncode `3221225477`（`0xC0000005`） |
| `test-matplotlib-20859` | evaluation_error | label `test_subfigure_legend` 無法唯一選取 |
| `test-xarray-6938` | evaluation_error | 422 passed、9 skipped；worker 把 selected P2P skipped 當錯誤 |
| `test-seaborn-3187` | completed，未 resolved | 247/248；Tk/Tcl GUI 依賴造成 P2P fail |

**Test split 目前 0/4 可用。**

---

# 4. 之前測試結果與主要失敗原因

## 4.1 已驗證的 reference / baseline

| Task | 結果 |
|---|---|
| `dev-sympy-20438` reference | F2P **2/2**、P2P **93/93**、resolved |
| `dev-django-12155` reference | F2P **1/1**、P2P **6/6**、resolved（修好 add/commit timeout 後） |
| `dev-requests-2931` | 正確 patch 的 F2P 1/1、P2P 83/84；唯一失敗是 Windows `test_expires_valid_str` |
| `dev-flask-5014` / `dev-pytest-5631` | LLM 多次 resolved |
| `dev-sphinx-10673` | 最新 5 次 2/5 resolved；3 次 0 edit、0 test |
| `dev-django-12155` LLM | timeout 修好後 5/5 resolved |

## 4.2 Sympy：最重要的失敗演化

### 最初的 baseline（prompt v13）

5 次 run：

- 0/5 resolved。
- 60 actions 用完。
- 3 個 patch 0。
- 1 個 patch 只加 import。
- 1 個半套 patch 造成 evaluation_error。
- 主要失敗：一直讀、沒有 edit / edit 太晚 / patch 只做一半。

### Notes v2 + phased（prompt v14，XFAIL 修正前）

3 次 run：

- 第一次 edit 提前到 step 13–15。
- Notes 的 `evidence`、`plan`、`ready_to_edit` 有被使用。
- 但 `test_sets.py` 回傳 95 passed、4 skipped（其實是 xfailed）。
- phased controller 把 `skipped` 判成 invalid，13–17 steps 就停止，沒有進入 repair。

### XFAIL 修正後（prompt v14 + phased）

3 次 run：

- 第一次 edit：step 11、14、15。
- `test_sets.py` 正確回報 95 passed、4 xfailed、status passed。
- phased controller 判定 visible test passed → phase done → agent 立即 finish。
- 3 次都在 12–17 steps 結束，0 resolved。
- 3 個 patch 都只修改 `sympy/sets/handlers/issubset.py`，沒有任何一個修改 `sympy/core/relational.py`。
- Evaluation 全部 evaluation_error：
  - `test_Eq`：AssertionError
  - `test_issue_19378`：`AttributeError: 'EmptySet' object has no attribute 'equals'`
- 原因：visible suite 不包含 hidden F2P；controller 把 broad visible pass 當成完成；patch 缺少第二個站點。

### 之後的新工具

- 已新增 `run_scratch_tests` 與 `repo-v3`。
- 已加入 prompt v15 的 conditional scratch-test rule。
- **截至本文，這些新功能尚未有新的真題 LLM run 結果。**

## 4.3 依任務的主要失敗原因

### Evaluation / 基礎設施

- **Requests**：Windows Python 3.9 + UTC+8 下 `time.mktime` 對 1970 年日期拋 `OverflowError`；`test_expires_valid_str` 是 baseline 失敗。
- **Pylint**：`tests/test_self.py` 需要 `py._path`；`py` 已補，但官方 P2P label `test_stdin[/mymodule.py]` 和 pytest 8 收集到的 absolute-path node ID 不一致。
- **scikit-learn**：`test_output_dataframe` 無法唯一選取；collection/label 問題。
- **Django**：prepare 的 `git add -A` / `git commit` 原本寫死 30 秒；Django 6,160 files / 37 MB，已改為 300 秒。
- **Test split**：Astropy native crash、Matplotlib label、Xarray skipped P2P、Seaborn Tk/Tcl。
- **XFAIL**：SymPy 的 4 個 `@XFAIL` 被 JUnit 表示成 `<skipped type="pytest.xfail">`；原本 handler 把它當成真正 skip，已修並升工具版本 3。
- **Evaluation exception**：candidate patch 讓測試拋例外時，worker 回報 `evaluation_error`，F2P/P2P 變成 unknown；這會掩蓋「patch 錯了」與「 evaluation 不完整」的差別。

### Agent 行為

- **Read loop / 分析癱瘓**：Sympy、Sphinx 的多個 baseline run 反覆讀同一檔案，`max_history=6` 讓 exact code 掉出窗口，model 重讀。
- **Notes v2 改善了第一次 edit 的時間**：從多數沒有 edit / 60 actions，改善到 step 11–17 就有 edit。
- **但 patch 不完整**：Sympy 的 plan 只包含 `ProductSet` / `issubset.py`，沒有把 issue 的 `Eq.simplify()` traceback 站點 `relational.py` 放進去。
- **False green**：XFAIL 修正後，broad `test_sets.py` 通過，controller 立即 done；agent 合理相信了目前可見測試，但 hidden F2P 仍失敗。
- **Hidden F2P 不可見**：visible suite 通過不等於 issue 已解；agent 沒有直接失敗訊號。
- **Sphinx**：3/5 失敗是 0 edit、0 test；36–42 steps 後 wall time 到。
- **Sympy baseline**：60 actions 用完；沒有 edit 或 edit 太晚。

### Scaffold / 預算

- **Sphinx**：wall time 600 秒是 binding constraint；不是 action 先到。
- **Sympy baseline**：max_actions=60 是 binding constraint；不是時間先到。
- **hxy phased**：`LOCATE_ACTIONS=12`、`VERIFY_*` reserve、`REPAIR_INSPECTION`、target fallback；它降低了 action 數量，但 30 actions 對某些 task 可能偏緊。
- **Budget 不同**：hxy 的實驗使用 40 steps / 30 actions / 20 分鐘 / 480k token；目前 Web 預設是 60 steps / 60 actions / 600 秒 / 16,384 per-response；兩者不能直接比較。
- **Hard edit trigger**：未實作。
- **最後 20% action 只能 edit/test**：未實作；這批 Sympy run 都在 step 12–17 結束，也不應該用這個 gate 解釋。
- **Public repro**：目前沒有加 Sympy 專用 fixture；這是一個 task-specific 的選項，不是一般 scaffold 的自然結果。

### Toolset 對照

- 早期 requests / pylint 有部分 run 使用 `toy-v2`；後來已改用 repo-v2。
- 現在 repo_split 預設 repo-v3；repo-v2 保留歷史對照。
- 比較 scaffold 時必須確認 `toolset`、`prompt_version`、`max_history`、`notes_limit`、預算一致。

## 4.4 hxy phased scaffold 的 4/4 結果

hxy 的 commit / notes 宣稱：

| 指標 | 舊版 | Phased v4 |
|---|---:|---:|
| 完整通過 | 3/4 | 4/4 |
| 需求通過 | 3/4 | 4/4 |
| 回歸通過 | 167/167 | 167/167 |
| 模型 token | 914,189 | 436,251 |

重要限制：

- 只涵蓋 4 題：Requests、Sphinx、pytest、Flask。
- 每題每組一次。
- Sphinx 使用了額外配置的公開復現。
- 使用 repo-v2 + prompt v13 / Notes v1，不是目前的 repo-v3 + prompt v15。
- 因此這應視為 pilot，不能直接套用到全部 8 dev 或 4 test。

---

# 5. 目前已完成 / 未完成

## 已實作

- 12 題 repo_split data、runtime、reference / test labels。
- baseline、none、reference、llm policies。
- repo-v1、repo-v2、repo-v3、repo-edit、toy-v2 toolsets。
- Web / CLI 單一 run、歷史頁、Run all dev/test、次數。
- hxy phased scaffold 的 CLI 與 Web 開關。
- Notes v2 / prompt v15。
- XFAIL 正確分類與工具版本 3。
- `run_scratch_tests` 與 repo-v3。
- `notes/failure_investigation.md` 的 failure log 格式。

## 尚未完成 / 需要決策

- Pylint P2P label resolution。
- scikit-learn collection/label。
- Requests Windows baseline 的處理方式（Linux / 排除 / known-failure）。
- Test split 4 題的環境修復。
- Sympy hidden F2P 的可見回饋：要加 public repro、用 self-test、還是改 prompt/plan。
- `run_scratch_tests` 與 phased verify/repair 的整合。
- baseline vs phased 在**相同 prompt / 相同 budget**下的完整對照。
- Qwen3-8B 本地模型實驗。
- 官方 Docker / Linux harness 驗證。
- 是否加入「最後 20% action 只能 edit/test」；目前未做。
- Hard edit trigger 暫時不做。

---

# 6. 相關檔案

| 位置 | 用途 |
|---|---|
| [agent_core/llm.py](../agent_core/llm.py) | LLM policy、prompt v15、Notes v2、context 管理 |
| [agent_core/agent.py](../agent_core/agent.py) | agent loop、budget、trajectory |
| [agent_core/workflow.py](../agent_core/workflow.py) | hxy phased v4 phase controller |
| [runtime/session.py](../runtime/session.py) | 工具執行、action budget、source tracking |
| [runtime/local.py](../runtime/local.py) | LocalEnvironment、workspace、visible test isolation |
| [tools/specs.py](../tools/specs.py) | 工具目錄與版本 |
| [tools/handlers.py](../tools/handlers.py) | 工具實作（含 `run_scratch_tests`） |
| [tools/toolsets.py](../tools/toolsets.py) | toolset 註冊表 |
| [experiments/repo_split/specs.py](../experiments/repo_split/specs.py) | repo_split 預設 toolset = repo-v3 |
| [experiments/repo_split/task.py](../experiments/repo_split/task.py) | task 準備、visibility、visible targets、evaluation |
| [experiments/repo_split/worker.py](../experiments/repo_split/worker.py) | hidden F2P/P2P evaluation worker |
| [web/server.py](../web/server.py) | Web run API、workflow 驗證、launch |
| [web/static/app.js](../web/static/app.js) | Web UI、workflow 開關、batch |
| [notes/failure_investigation.md](../notes/failure_investigation.md) | 逐個失敗樣例的調查 |
| [notes/tool-versioning.md](../notes/tool-versioning.md) | 工具版本規則 |
| [docs/interfaces.md](interfaces.md) | 契約與版本歷史 |
| [docs/progress.md](progress.md) | 進度與變更記錄 |

---

# 7. 一句話總結

**這個專案已經有可比較的 12 題 repo_split、完整的工具/評測流程、Notes v2、phased scaffold 與 scratch-test 能力；目前真正的瓶頸不再是「模型找不到檔案」，而是（1）部分 task 的 evaluation 環境/標籤不可靠，（2）visible tests 與 hidden F2P 之間缺少可靠回饋，（3）模型在 visible suite 通過後會過早 finish，以及（4）缺少在相同預算下、跨 8 個 dev 的穩定 baseline/phased 對照。**

# 8. 備註

- 上述結果來自本機 run；目前 `official_harness=false`。
- 最新 3 次 Sympy phased run（steps 12–17、patch 1381/1400/1681）是 **prompt v14 + phased + XFAIL 修正後**的結果；尚未有 prompt v15 + repo-v3 的實跑結果。
- 目前 worktree 有多項未 commit 修改；執行 Web 前需重啟 server 以載入最新 prompt / toolset / backend。
