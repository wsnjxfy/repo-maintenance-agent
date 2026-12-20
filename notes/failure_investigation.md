# 失敗樣例調查（Failure Investigation）

> 目的：把每一個失敗的 run 當成一個可追蹤的樣例，保存「觀察 → 證據 → 原因假設 → 分類 → 後續實驗」，避免每次重新翻 trajectory。
>
> 這不是結果排行榜，也不是對模型的總體評價；它是一份 **failure log**。
>
> 目前範圍：`dev-sympy-20438` 最新 5 個 baseline run（2026-12-02）。
>
> 最後更新：2026-12-12

---

## 使用方式

1. 每次要調查一個新失敗，先在「索引」加一列，再複製最後的「樣例模板」。
2. 資料來源固定為：
   - `summary.json`：status、patch、evaluation、metrics
   - `trajectory.jsonl`：每一步 action、observation、note
   - `evaluation/outputs/test.stdout.log`：evaluator 的測試輸出
   - `llm_calls.jsonl`：token、finish_reason、錯誤
3. **不要事後改寫舊觀察**。如果後來有新結論，在該樣例下面加 `Update (日期)`。
4. 原因分析要區分「已證實的觀察」和「推測」。不把推測寫成事實。

### 分類代碼

| Code | 意思 |
|---|---|
| `INFRA` | 環境、prepare、native crash、依賴問題 |
| `EVAL_LABEL` | evaluator 的 label / collection 問題 |
| `EVAL_ERROR` | 測試拋例外，讓 evaluation 變成 unknown |
| `NO_EDIT` | 完全沒有有效 edit |
| `LATE_EDIT` | 在最後一步才 edit，沒有時間補救 |
| `INCOMPLETE_PATCH` | patch 只覆蓋部分必要修改 |
| `WRONG_PATCH` | patch 改錯位置或語義 |
| `REGRESSION` | patch 造成 P2P 回歸 |
| `CONTEXT_EVICTION` | 已讀內容掉出 history，模型重新讀取 |
| `NO_DEADLINE` | prompt/loop 沒有強制從 exploration 切換到 edit |
| `BUDGET` | steps / actions / wall / tokens 用完 |
| `TEST_FEEDBACK` | hidden/visible test 沒有提供有效訊號 |
| `SEARCH_NOISE` | 搜尋結果太廣，沒有收斂 |

---

## 索引

| ID | Task | Run | 日期 | 結果 | Labels | 狀態 |
|---|---|---|---|---|---|---|
| F-0001 | dev-sympy-20438 | [20261202-020430](<../runs/web/20261202-020430-95a45d>) | 2026-12-02 | patch 0；F2P 0/2、P2P 93/93 | `NO_EDIT`, `REGRESSION`, `CONTEXT_EVICTION` | 已分析 |
| F-0002 | dev-sympy-20438 | [20261202-021329](<../runs/web/20261202-021329-1ebfe9>) | 2026-12-02 | patch 0；F2P 0/2、P2P 93/93 | `NO_EDIT`, `CONTEXT_EVICTION`, `BUDGET` | 已分析 |
| F-0003 | dev-sympy-20438 | [20261202-022249](<../runs/web/20261202-022249-0f7a58>) | 2026-12-02 | patch 0；F2P 0/2、P2P 93/93 | `NO_EDIT`, `CONTEXT_EVICTION`, `BUDGET` | 已分析 |
| F-0004 | dev-sympy-20438 | [20261202-023353](<../runs/web/20261202-023353-03e968>) | 2026-12-02 | patch 1065；evaluation_error | `INCOMPLETE_PATCH`, `EVAL_ERROR` | 已分析 |
| F-0005 | dev-sympy-20438 | [20261202-024212](<../runs/web/20261202-024212-7cbb47>) | 2026-12-02 | patch 657；F2P 0/2、P2P 93/93 | `LATE_EDIT`, `INCOMPLETE_PATCH`, `BUDGET` | 已分析 |

---

## 共同背景

- Task：`dev-sympy-20438`（`sympy/sympy`，issue 20438）
- Model：DeepSeek Flash
- Policy：`llm`
- Toolset：`repo-v2`（14 tools）
- Prompt：v13
- Budget：`max_steps=60`、`max_actions=60`、`wall_time=600s`、`max_tokens=16384`
- Context：`max_history=6`、`observation_limit=12000`、`read_repeat_warning=5`、`stale_edit_steps=10`
- 這批全部是 **baseline**，不是 hxy 的 `--workflow phased`。

### Reference 已證明 task 可解

[dev-sympy-20438 reference run](<../runs/dev-sympy-20438-20261201-232142-fa0b22>)

```text
resolved: true
F2P: 2/2
P2P: 93/93
```

所以這些失敗不是 test data 壞掉，也不是 reference patch 不存在；問題在 agent 的解題行為。

### F2P 要求

```python
assert Eq(ProductSet({1}, {2}), Interval(1, 2)) is S.false
assert b.is_subset(c) is True
assert Eq(c, b).simplify() is S.true
```

需要兩個相距很遠的修改：

1. `ProductSet` / `FiniteSet` 的 subset 規則（`sympy/sets/sets.py` 或 `sympy/sets/handlers/issubset.py`）
2. `Eq` / `relational._eval_simplify` 對非 `Expr` 的 Set 參數的保護（`sympy/core/relational.py`）

---

## F-0001 `20261202-020430-95a45d`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [20261202-020430-95a45d](<../runs/web/20261202-020430-95a45d>) |
| Agent status | `budget_exhausted` |
| Steps / actions | 60 / 60 |
| Wall | 538.5s |
| Patch | 0 bytes |
| Evaluation | `completed`；F2P 0/2、P2P 93/93 |
| Tools | 30 `read_lines`、16 search、1 `replace_text`、2 `run_visible_tests`、1 `revert_file` |

### 症狀

- 模型在 step 35 真的做了 `replace_text`。
- step 36 跑 visible tests：92 passed / 3 failed。
- step 41 直接 `revert_file`，patch 回到 0。
- 之後 19 個 action 都在讀 `sets.py` / `issubset.py`，最後沒有再 edit。

### 證據

- 第一次 note 同時提到兩個修正點：**step 11**。
- 重複讀取：
  - `sympy/sets/handlers/issubset.py[1:140]`：steps **3, 21, 38, 46**
  - `sympy/sets/sets.py[692:830]`：steps **10, 55**
- 重複間隔最大 **45 steps**，遠超 `max_history=6`。
- 90 秒的 visible test 失敗讓模型選擇 revert，而不是查看失敗是否與 patch 有關。

### 原因分析

**已證實：**

1. 模型不是找不到位置；step 11 的 note 已經指出 `ProductSet` 缺 `_eval_is_subset`，且 `Complement` 缺 `equals`。
2. 它有一次有效 edit，但 visible tests 出現 3 個失敗後直接 revert；沒有把「這 3 個失敗是否為既有問題」與 patch 分開。
3. Revert 後 context 已丟失，又開始新一輪讀取，沒有時間重新 patch。

**推測：**

- 3 個 visible failures 中可能包含測試本身或既有行為，但模型沒有足夠的 baseline 資訊判斷。
- 它把「有失敗」直接解讀成「patch 錯」，採取了最保守的 revert。

### 分類

`NO_EDIT`（最終沒有有效 patch）、`REGRESSION`（visible test 失敗後 revert）、`CONTEXT_EVICTION`

### 後續

- 在 edit 後先跑**最小可見測試**，不要一開始跑整個檔案。
- 保存 `show_diff` 與 test failure 的對應關係；不要讓模型只看到「3 failed」就 revert。
- 如果 visible test 不是 F2P，要在 prompt/工具回饋中明確標示「這不是官方驗收」。

---

## F-0002 `20261202-021329-1ebfe9`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [20261202-021329-1ebfe9](<../runs/web/20261202-021329-1ebfe9>) |
| Agent status | `budget_exhausted` |
| Steps / actions | 60 / 60 |
| Wall | 558.3s |
| Patch | 0 bytes |
| Evaluation | `completed`；F2P 0/2、P2P 93/93 |
| Tools | 34 `read_lines`、22 search、0 edit |

### 症狀

- 完全沒有 edit。
- 第一次 note 同時提到兩個修正點：**step 20**。
- 之後 40 個 action 全部是 read/search，最後 action 是讀 `sets.py[355:425]`。

### 證據

- 重複讀取：
  - `issubset.py[1:135]`：steps **12, 30, 52**（間隔 18、22）
  - `relational.py[280:320]`：steps **28, 59**（間隔 31）
  - `issubset.py[1:60]`：steps **38, 45**（間隔 7）
- 它已經知道：
  - `ProductSet` 沒有 `_eval_is_subset`；
  - `relational.py` 的 `dif.equals(0)` 會讓 `Complement` 崩潰。
- 但 note 一直寫「讀完後立即修改」，下一個 action 仍是 read。

### 原因分析

**已證實：**

1. 不是工具錯誤：所有 read/search 都 `ok=True`。
2. 不是找不到：note 已指出兩個修改點。
3. 沒有 edit deadline；`stale_edit_steps=10` 只有警告。
4. 重複讀取間隔 > `max_history=6`，先前讀到的精確程式碼已不在 context。

**推測：**

- 模型想要「先確認 `Set.is_subset` 的完整回退邏輯」再動手，但這個確認永遠可以再多讀一段。
- `search_text("is_subset")` 回傳太多匹配，模型一直換關鍵字，沒有收斂到單一 patch。

### 分類

`NO_EDIT`、`CONTEXT_EVICTION`、`NO_DEADLINE`、`BUDGET`

### 後續

- 在 note 已包含「兩個必要修改」時，強制下一個 action 是 edit。
- 保留已讀的精確 code snippet，而不是只有 finding summary。
- 對同一檔案重複讀取超過 2–3 次直接阻擋。

---

## F-0003 `20261202-022249-0f7a58`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [20261202-022249-0f7a58](<../runs/web/20261202-022249-0f7a58>) |
| Agent status | `budget_exhausted` |
| Steps / actions | 60 / 59 |
| Wall | 662.9s |
| Patch | 0 bytes |
| Evaluation | `completed`；F2P 0/2、P2P 93/93 |
| Tools | 34 `read_lines`、19 search、0 edit |

### 症狀

- 完全沒有 edit。
- 第一次 note 同時提到兩個修正點：**step 36**。
- 之後 24 個 action 仍是 read/search；最後 step 60 `read_lines` 直接撞 wall-time limit（`ok=False`）。

### 證據

- 重複讀取：
  - `issubset.py[1:135]`：steps **18, 45, 53**
  - `sets.py[692:830]`：steps **31, 42**
  - `sets.py[830:900]`：steps **20, 34**
- 它已經知道要補 `(ProductSet, FiniteSet)` handler，且要修 `relational.py` 的 `Complement.equals`。
- 但一直讀 `relational.py[285:330]`、`sets.py` 的 ProductSet 類，沒有 patch。

### 原因分析

**已證實：**

1. 診斷正確但沒有行動。
2. Wall time 與 action 都用完：59 actions、662.9s。
3. 最後一個 action 已因 wall-time 被拒，代表它連「讀完再改」的時間都沒有。

**推測：**

- 與 F-0002 相同：缺少 edit deadline 與程式碼記憶。
- 它可能想在 `relational.py` 找一個安全的最小修改，但一直沒有決定要 guard 哪一行。

### 分類

`NO_EDIT`、`CONTEXT_EVICTION`、`NO_DEADLINE`、`BUDGET`

### 後續

- 用 `time-to-first-edit` 當指標；這題應在 step 20 前出現第一個 edit。
- 把「已確認的修改點」寫成一個 patch plan，而不是無限期讀取。

---

## F-0004 `20261202-023353-03e968`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [20261202-023353-03e968](<../runs/web/20261202-023353-03e968>) |
| Agent status | `budget_exhausted` |
| Steps / actions | 60 / 60 |
| Wall | 497.2s |
| Patch | 1065 bytes |
| Evaluation | `evaluation_error`（F2P/P2P unknown） |
| Tools | 29 `read_lines`、20 search、1 `replace_text`、1 `apply_patch`、1 `run_visible_tests` |

### 症狀

- step 13 `replace_text`、step 29 `apply_patch`，patch 1065 bytes。
- step 30 跑 visible tests：`status=skipped`，95 passed、0 failed，沒有有效 F2P 回饋。
- Patch 只加了：
  ```python
  @dispatch(ProductSet, FiniteSet)
  def is_subset_sets(...):
      ...
  ```
  沒有修改 `relational.py`。
- Evaluation 時 `test_issue_19378` 拋：
  ```text
  AttributeError: 'EmptySet' object has no attribute 'equals'
  ```
  `worker.py` 把 test exception 當成整體 evaluation 不完整，變成 `evaluation_error`。

### 證據

- 第一次 note 同時提到兩個修正點：**step 21**。
- Patch 之後還有 31 個 action 在讀 `sets.py`、`issubset.py`、`relational.py`，但沒有再修正。
- `read_lines` 重複：
  - `issubset.py[1:140]`：steps **5, 19, 26**
  - `issubset.py[1:160]`：steps **12, 59**
  - `sets.py[375:400]`：steps **23, 39**

### 原因分析

**已證實：**

1. Patch 只覆蓋 subset 的一半，沒有處理 `Eq`/`relational`。
2. 即使 visible tests 回報 skipped，模型仍繼續讀，沒有把「沒有有效測試」轉成「需要檢查 Eq 路徑」。
3. Evaluator 將 test exception 當成 `evaluation_error`，因此分數未知；但即使正常記 FAILED，F2P 仍然 0/2。

**推測：**

- 模型認為 `ProductSet` dispatch 已足夠，沒有把 `Eq(c,b).simplify()` 視為同一任務的另一半。
- 它在 patch 後仍不確定，於是繼續讀，但沒有再 edit。

### 分類

`INCOMPLETE_PATCH`、`EVAL_ERROR`、`TEST_FEEDBACK`

### 後續

- Evaluator：test exception 應記成該 label 的 `FAILED`，不要讓整體 evaluation 變 unknown。
- Agent：patch 前要求一個「兩個修改點都覆盖」的檢查清單；只覆蓋一個檔案不算完成。
- 對 `skipped` 的 visible test 要明確提示「這不是有效驗證」。

---

## F-0005 `20261202-024212-7cbb47`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [20261202-024212-7cbb47](<../runs/web/20261202-024212-7cbb47>) |
| Agent status | `budget_exhausted` |
| Steps / actions | 60 / 60 |
| Wall | 494.3s |
| Patch | 657 bytes |
| Evaluation | `completed`；F2P 0/2、P2P 93/93 |
| Tools | 34 `read_lines`、17 search、1 `edit_lines` |

### 症狀

- 第一次 note 同時提到兩個修正點：**step 43**。
- 之後仍讀了 17 個 action，直到 **step 60** 才 `edit_lines`。
- Patch 657 bytes，實際只加了：
  ```python
  from sympy.sets.sets import FiniteSet, Interval, ProductSet, Set, Union
  ```
  沒有 handler，也沒有 `relational.py` 修改。
- 沒有 action 可以再補，兩個 F2P 都失敗。

### 證據

- `issubset.py[1:135]` 在 steps **11, 18, 38, 56** 重複讀取（間隔 7、20、18）。
- `sets.py` 被讀 22 次；`test_sets.py` 4 次。
- 最後 12 個 action 全是 read/search，step 60 才 edit。

### 原因分析

**已證實：**

1. 不是找不到：step 43 已知道 `ProductSet` 缺 `_eval_is_subset`。
2. 它一直讀到 action 用完，最後只放進一個 import。
3. `max_actions=60` 是最直接的 binding constraint；即使 wall 還有時間，也沒有 action 了。

**推測：**

- 模型在最後一刻才決定「先加 import 再說」，但沒有 action 寫 handler。
- 與 F-0002/F-0003 相同的 context 問題：每次要 patch 時，精確內容已丟失。

### 分類

`LATE_EDIT`、`INCOMPLETE_PATCH`、`CONTEXT_EVICTION`、`BUDGET`

### 後續

- 把「最後 10 個 actions」保留給 edit/test，而不是讓 read 用到 60。
- 在 step 40 左右強制要求 patch plan。
- 不要在最後一步才做第一個 edit；`time-to-first-edit` 應納入指標。

---

## 跨樣例分析

### 1. 不是工具錯誤，是自願的讀取迴圈

- 5 個 run 的 read/search 幾乎全部 `ok=True`；只有 F-0003 最後一步因 wall-time 被拒。
- 沒有「同一個失敗工具呼叫被重試」的模式；模型是主動選擇再讀一次。

### 2. `max_history=6` + note 不保存程式碼

| 現象 | 數據 |
|---|---|
| 同一 range 重複讀取 | 最多 4 次 |
| 重複間隔 | 最長 45–47 steps |
| `read_lines` 總數 | 29–34 |
| `search` 總數 | 16–22 |

note 的 schema 只有 `finding / relevance / next`，沒有精確 code snippet；等模型要寫 `replace_text` / `edit_lines` 時，必須重新取得 old lines。這是「不斷用 action」最直接的原因之一。

### 3. 已經知道兩個修改點，但沒有 edit deadline

| Run | 第一次同時提到兩個修正點 | 之後的 actions | 有效 edit |
|---|---:|---:|---|
| F-0001 | step 11 | 49 | step 35，但 revert |
| F-0002 | step 20 | 40 | 無 |
| F-0003 | step 36 | 24 | 無 |
| F-0004 | step 21 | 39 | 有，但只做半套 |
| F-0005 | step 43 | 17 | step 60，只加 import |

模型在 note 裡多次寫「讀完後立即修改」，但沒有機制強制它把下一個 action 換成 edit。

### 4. Sympy 需要「兩個站點」的修改

- `ProductSet` subset：`sets.py` / `issubset.py`
- `Eq`/`relational`：`relational.py`

模型在兩邊來回讀，切換檔案會加速 context eviction。即使它知道兩個點，也常只完成其中一個。

### 5. Hidden F2P 沒有直接回饋

- 官方 `test_Eq` / `test_issue_19378` 只在 evaluation 的 test patch 中出現，agent workspace 看不到。
- Visible `test_sets.py` 不是 F2P；F-0001 看到 3 個 visible failures 就 revert，F-0004 的 visible test 則是 `skipped`。
- 模型只能靠讀程式碼推論，沒有「跑這個 test 就知道对不对」的收斂訊號。

### 6. Search noise

`search_text("is_subset", "sympy/sets")` 回傳 `fancysets.py`、`handlers/intersection.py`、`handlers/issubset.py` 等大量匹配；模型一直換關鍵字：

```text
is_subset
_eval_is_subset
def is_subset
class ProductSet
ProductSet
def equals
is_finite_set
```

這些搜尋都成功，但沒有 ranking 或 exact target，於是每次都多讀幾個相鄰 range。

### 7. Evaluator 把 test exception 變成 unknown

F-0004 的 patch 讓 `test_issue_19378` 拋 `AttributeError`；`worker.py` 沒有把該 label 記成 FAILED，而是整體 `evaluation_error`。這讓「patch 錯」與「環境壞」看起來一樣。

### 原因信心程度

| 原因 | 信心 | 依據 |
|---|---|---|
| Context eviction / 重讀 | 高 | 重複 range 間隔 45+ steps；note 無 code |
| 沒有 edit deadline | 高 | 已知兩個修改點後仍 24–49 actions 未 edit |
| 兩個站點的 patch 複雜度 | 中高 | 多數 patch 只覆蓋其中一個 |
| Hidden/visible test 回饋不足 | 中 | F-0001 revert、F-0004 skipped |
| Search noise | 中 | 多次換關鍵字、讀相鄰 range |
| 模型本身過度謹慎 | 低–中 | 無法直接觀察；只能從行為推測 |
| Tool bug | 低 | 幾乎所有 tool call 都成功 |

---

## 對 scaffold 的啟示（待實驗驗證）

1. **把已讀程式碼放進結構化記憶**：note 應可附 `path:start-end` + 精確 snippet，或提供 scratchpad，避免重讀。
2. **硬性 edit deadline**：當 note 已包含兩個修改點，下一個 action 必須是 edit。
3. **保留最後 10 個 actions**：不要讓 read/search 用完全部 60。
4. **重複讀取硬上限**：同一檔案/range 超過 2–3 次就阻擋，要求先 patch。
5. **Narrow visible target / test target fallback**：讓模型有一個可執行的小測試，而不是只讀 visible test_sets。
6. **Evaluator 區分 FAILED / ERROR**：test exception 記成 label FAILED，不要整體 unknown。
7. **使用 hxy 的 phased workflow 做對照**：
   ```powershell
   .\.venv\Scripts\python.exe -B -m scripts.run_task `
     --task dev-sympy-20438 `
     --policy llm `
     --toolset repo-v2 `
     --workflow phased `
     --preflight
   ```
   目前 Web UI 沒有暴露 `workflow`，要用 CLI。

### 建議的下一步實驗

- Baseline vs phased，各 3–5 次，同一 model / prompt / budget。
- 指標：
  - `time-to-first-edit`
  - `actions-after-diagnosis`（第一次 note 同時提到兩個修正點之後的 actions）
  - patch 是否同時覆蓋 `sets.py`/`issubset.py` 與 `relational.py`
  - F2P 2/2、P2P 93/93
  - tokens / wall time
- 成功標準不是「全部 60 actions 用完」，而是「在 20–30 actions 內產生完整 patch 並通過 F2P」。

---

## 樣例模板

```markdown
## F-XXXX `<run-id>`

### Metadata

| 欄位 | 值 |
|---|---|
| Run | [<run-id>](<../runs/...>) |
| Agent status | |
| Steps / actions | |
| Wall | |
| Patch | |
| Evaluation | |
| Tools | |

### 症狀

### 證據

- 第一次 note 同時提到關鍵修正點：step ...
- 重複讀取：...
- Visible test：...
- Evaluation error：...

### 原因分析

**已證實：**

**推測：**

### 分類

`...`, `...`

### 後續

- ...
```
