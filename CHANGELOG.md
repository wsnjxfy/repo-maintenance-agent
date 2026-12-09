# 项目更新记录

每次更新单独一节，最新的放在最上面。新增记录署名统一填 `hxy`。每个文件单独一行，用仓库相对路径，写清是新增、修改还是删除，以及它在这次更新中的作用。提交或合并后补上链接。实验过程见[进度记录](docs/progress.md)。

## 2026-12-09 发布可选的 phased v4 工作流

`hxy` · CLI 使用 `--policy llm --toolset repo-v2 --workflow phased`。

工作流限制广泛定位，为改后验证和修正预留步骤、动作、时间和 token。定位收紧后，
Agent 会收到仍可执行的操作。阶段拦截计入决策步，实际工具失败独立计数。

改后公开测试收集失败、超时或目标缺失时，控制器可改用已配置的小范围公开节点，
或纠正唯一可确认的测试路径。有效断言失败后允许限量查看测试、源码和当前 diff。
有效源码修正触发同节点、同有效超时复测。Pylint 公开测试在一次性副本中执行。

四道 dev 题的同预算独立验收显示，远端旧版完整通过 3/4，冻结 v4 完整通过 4/4。
四题记录的总 token 从 914,189 降至 436,251。每题每组一次。三组共用校准环境和
一条实验中额外配置的 Sphinx 公开复现，具体设置见[测试笔记](notes/testing.md)。

| 变更 | 文件 | 用途 |
| --- | --- | --- |
| 修改 | `agent_core/agent.py` | 调度控制器动作，并记录阶段拦截和真实工具错误。 |
| 修改 | `agent_core/llm.py` | 检查请求与重试的阶段预算，记录实际用量。 |
| 新增 | `agent_core/workflow.py` | 实现定位、编辑、验证、修正和同目标复测。 |
| 修改 | `run.py` | 装配可选阶段工作流，记录版本、轨迹和修正信息。 |
| 修改 | `scripts/run_task.py` | 为 CLI 加入工作流选项和预检。 |
| 修改 | `runtime/session.py` | 报告动作和墙钟余额，跟踪实际源码变化。 |
| 修改 | `runtime/local.py` | 在独立工作区运行配置的可见测试。 |
| 修改 | `runtime/process.py` | 按任务指定源码目录设置进程导入环境。 |
| 修改 | `tools/handlers.py` | 提供可确认的缺失测试路径纠正候选。 |
| 修改 | `tools/specs.py` | 将可见测试工具升级到版本 2。 |
| 修改 | `experiments/repo_split/task.py` | 配置公开目标，并准备受保护的运行时文件。 |
| 新增 | `experiments/repo_split/fixtures/pylint_recursive_ignore.py` | 从公开题面复现 Pylint 递归忽略路径问题。 |
| 修改 | `experiments/repo_split/runtime.py` | 补齐归档的运行时版本信息。 |
| 修改 | `experiments/repo_split/runtime-recipes.json` | 固定分组任务所需的兼容依赖。 |
| 修改 | `experiments/repo_split/evaluate.py` | 规范独立评测执行目录和用例身份校对。 |
| 修改 | `experiments/repo_split/worker.py` | 从明确的源码副本收集独立验收用例。 |
| 新增 | `agent_core/tests/test_phased_workflow.py` | 覆盖阶段限制、预算、测试目标恢复和修正复测。 |
| 新增 | `runtime/tests/test_visible_test_isolation.py` | 测试副本导入、缓存隔离和时限。 |
| 新增 | `runtime/tests/test_workflow_session.py` | 覆盖动作预算以及源码和测试产物的区分。 |
| 修改 | `runtime/tests/test_process_env.py` | 覆盖指定的源码导入目录。 |
| 修改 | `tools/tests/test_visible_tests.py` | 检查纠正目标的唯一性、来源和参数。 |
| 修改 | `experiments/repo_split/tests/test_evaluate.py` | 覆盖独立评测目录和跨平台用例身份。 |
| 修改 | `mvp/tests/test_demo.py` | 检查结果记录中的可见测试工具版本。 |
| 修改 | `web/tests/test_run_task.py` | 验证 CLI 工具集、工作流选项和预检。 |
| 修改 | `notes/testing.md` | 记录启用方式、预算和四题实验设置。 |

## 2026-12-02 修正 Web 的单文件和多文件标签

`hxy` · [Web 标签变更历史](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/web/static/app.js)

任务选择和历史筛选统一按清单中参考补丁涉及的源文件数显示标签。Pylint 7080 的参考补丁只改动 `pylint/lint/expand_modules.py`，因此标为 `single`。dev 的 8 题为 4 单 4 多，test 的 4 题为 2 单 2 多，两组的单文件和多文件比例均为 1∶1。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `experiments/repo_split/specs.py` | 从任务清单读取源文件数并检查其为正整数。 |
| 修改 | `tasks/registry.py` | 将分组任务的源文件数公开给任务目录接口。 |
| 修改 | `web/static/app.js` | 用任务目录返回的源文件数生成标签，移除手写名单。 |
| 修改 | `web/static/index.html` | 更新脚本版本，刷新页面即可加载新标签。 |
| 修改 | `web/tests/test_server.py` | 对照清单检查每题的文件数和分组比例，并将模拟运行记录写入临时目录。 |
| 修改 | `CHANGELOG.md` | 记录标签来源和修正后的分组数量。 |

## 2026-11-29 平衡 12 个 Verified 样例并开放工具集选择

`hxy` · 本地调整

分组样例仅使用原有的 12 个 SWE-bench Verified 仓库，移除 PDM、Dynaconf 和 Tablib。Pylint 从 8898 换为同仓库的单文件题 7080，dev 为 4 道单文件和 4 道多文件，test 为 2 道单文件和 2 道多文件。Web 和 CLI 默认使用 `repo-v2`，也可以手动切换工具集。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `experiments/repo_split/catalog.json` | 保留 Verified 样例，替换 Pylint 实例并记录参考修复的源码文件数。 |
| 修改 | `experiments/repo_split/specs.py` | 更新任务和分组校验，设置默认工具集。 |
| 修改 | `experiments/repo_split/runtime-recipes.json` | 移除不再接入的环境配方，加入 Pylint 7080 的依赖。 |
| 修改 | `experiments/repo_split/runtime.py` | 移除 PDM 专用的运行时文件规则。 |
| 修改 | `experiments/repo_split/prepare.py` | 使准备命令的帮助与当前清单一致。 |
| 修改 | `tasks/registry.py` | 解除分组样例的工具集锁定。 |
| 修改 | `experiments/repo_split/tests/test_catalog.py` | 验证来源、组内比例、任务注册和工具集配置。 |
| 修改 | `experiments/repo_split/README.md` | 更新分组清单、预检命令和工具集说明。 |
| 修改 | `CHANGELOG.md` | 记录本地调整。 |

## 2026-11-29 接入 15 仓库 dev/test 样例

`hxy` · 本地验证

将 10 道开发题和 5 道留测题接入统一 CLI 与 Web。逐题准备独立的本机 Python 环境，核对冻结源码导入，并验证 CLI 与 Web 的默认 llm 预检。15 道样例均未启动，原版与参考补丁的基准校准待做。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `experiments/repo_split/__init__.py` | 声明本地仓库划分任务包。 |
| 新增 | `experiments/repo_split/specs.py` | 校验仓库分组并定义入口与源码目录。 |
| 新增 | `experiments/repo_split/catalog.json` | 固定 15 题的仓库、版本、数据来源和分组。 |
| 新增 | `experiments/repo_split/runtime-recipes.json` | 记录各题的解释器版本和依赖版本。 |
| 新增 | `experiments/repo_split/prepare.py` | 在本地下载固定材料并分离解题端和评测端输入。 |
| 新增 | `experiments/repo_split/runtime.py` | 规范化内部符号链接，生成本机源码导入证据。 |
| 新增 | `experiments/repo_split/task.py` | 构建解题工作区，校验控制端评测材料。 |
| 新增 | `experiments/repo_split/evaluate.py` | 独立应用候选和测试补丁，记录导入与评分。 |
| 新增 | `experiments/repo_split/worker.py` | 在本机环境按冻结标签选择用例和记录结果。 |
| 新增 | `experiments/repo_split/tests/test_evaluate.py` | 用合成夹具核对链接物化及评测副本隔离。 |
| 新增 | `experiments/repo_split/tests/test_catalog.py` | 验证公开清单和缺少本地材料时的预检。 |
| 新增 | `experiments/repo_split/README.md` | 记录分组入口、环境和评测边界。 |
| 修改 | `tasks/registry.py` | 注册 15 道本地题及运行前检查。 |
| 修改 | `scripts/run_task.py` | 提供仅检查的 CLI 预检，约束本地留测工具集。 |
| 修改 | `tools/toolsets.py` | 增加解题阶段不执行宿主代码的工具集。 |
| 修改 | `web/server.py` | 在 Web 启动入口校验固定工具集。 |
| 修改 | `web/static/app.js` | 展示开发和留测分组及固定工具集。 |


## 2026-11-28 接入四个 SWE-bench Verified 开发样例

`hxy` · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

四题通过统一 Web 和 CLI 入口提供 `none`、`reference`、`llm`。每题有独立的公开需求检查和回归检查。数据、参考补丁和运行产物保留在本地。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `experiments/verified_samples/README.md` | 记录四题行为、环境准备和三种策略的入口。 |
| 新增 | `experiments/verified_samples/__init__.py` | 声明 Verified 开发样例包。 |
| 新增 | `experiments/verified_samples/checks/flask_5014.py` | 检查空名称 Blueprint 被拒绝及非空名称仍可创建。 |
| 新增 | `experiments/verified_samples/checks/sympy_23262.py` | 检查 lambdify 的单元素和双元素元组行为。 |
| 新增 | `experiments/verified_samples/checks/pytest_10051.py` | 检查 caplog.clear() 后两种日志查询同步及原有捕获行为。 |
| 新增 | `experiments/verified_samples/checks/pylint_7080.py` | 检查递归扫描是否遵守 ignore-paths。 |
| 新增 | `experiments/verified_samples/evaluate.py` | 在独立副本应用候选补丁并记录公开检查。 |
| 新增 | `experiments/verified_samples/prepare.py` | 准备固定样例材料，处理 Windows 发布目录的瞬时占用。 |
| 新增 | `experiments/verified_samples/specs.py` | 记录四题 ID、基线和专用 Python 依赖。 |
| 新增 | `experiments/verified_samples/task.py` | 实现样例工作区准备和统一评测入口。 |
| 新增 | `experiments/verified_samples/worker.py` | 执行公开检查并核对源码导入来源。 |
| 修改 | `scripts/run_task.py` | 通过任务自身的参考策略处理 reference。 |
| 修改 | `tasks/registry.py` | 注册四题和 llm 预检，为模型提供基本定位工具。 |
| 修改 | `CHANGELOG.md` | 记录四题接入范围。 |

## 2026-11-20 修复 Windows CI 的评测路径误判

`hxy` · 已提交 · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

`7552ad6` 的 Windows CI 在路径检查时混用了短路径和完整路径，误将工作区内的补丁目标判为越界。评测器在创建输出目录后统一解析完整路径，再建立工作区。

新增测试在修复前均能复现误判，覆盖带父目录片段的输出路径，以及 Windows 真实 8.3 别名下的空补丁和非空候选补丁。修复后在本地 Windows 的 Python 3.12、pytest 8.3.3 环境通过全部 113 项测试，其中 MVP 37 项、仓库工具 23 项、Sphinx 实验 53 项。两平台运行结果见 [GitHub Actions](https://github.com/wsnjxfy/repo-maintenance-agent/actions?query=branch%3Ahxy)。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `experiments/sphinx_7462/evaluate.py` | 创建输出目录后规范化路径，使工作区根目录与补丁目标使用一致的路径格式。 |
| 修改 | `experiments/sphinx_7462/tests/test_evaluate.py` | 增加路径别名回归测试，并在读取判定结果前检查其类型，保留原始失败信息。 |
| 修改 | `CHANGELOG.md` | 记录 Windows CI 失败原因、修复范围和验证结果。 |

## 2026-11-20 新增 Sphinx 基线、JSON 容错、文本替换和阶段控制

`hxy` · 已提交 · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

基于 Charles 的目录重构 [a52d5b7](https://github.com/wsnjxfy/repo-maintenance-agent/commit/a52d5b7d6f79bd902a8399ffb394ed447e0d5451)，加入可重复运行的 Sphinx Agent 基线、严格解析失败后的 JSON 容错，以及可选的 `replace_text` 和编辑阶段控制。

验证通过 37 项教学 MVP 测试、23 项仓库工具测试和 51 项 Sphinx 实验测试。MVP 使用 Python 3.12，工具和实验测试复用已有 Python 3.9.20、pytest 8.3.3 环境。模型调用使用模拟响应或注入的假传输。备份、逐项校验和测试日志位于被 Git 忽略的 `mvp/runs/`。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `experiments/sphinx_7462/baseline.py` | 保留工作区准备、动作预算、自动日志、补丁冻结和独立验收流程，导入改用新目录。 |
| 新增 | `experiments/sphinx_7462/edit_phases.py` | 保留定位、编辑和验证阶段，以及读取额度和验证预算预留。 |
| 新增 | `experiments/sphinx_7462/edit_transition.py` | 保留可选的一次性编辑提醒，供既有对照实验使用。 |
| 新增 | `experiments/sphinx_7462/tests/test_action_parsing.py` | 保留严格解析优先、JSON 容错、参数归一化和多动作反馈检查。 |
| 新增 | `experiments/sphinx_7462/tests/test_baseline.py` | 保留模拟闭环、预算停止、失败处理、补丁导出与独立验收检查。 |
| 新增 | `experiments/sphinx_7462/tests/test_deepseek_baseline.py` | 保留假传输下的请求、用量记录和费用预算检查。 |
| 新增 | `experiments/sphinx_7462/tests/test_edit_phases.py` | 保留阶段切换、定向读取、编辑后验证和预算预留检查。 |
| 新增 | `experiments/sphinx_7462/tests/test_edit_transition.py` | 保留重复读取、零匹配搜索和提醒触发时机检查。 |
| 新增 | `hj10/action_parsing.py` | 从原本地 `mvp/hj10/` 迁入，统一 JSON 提取和参数归一化。 |
| 新增 | `tooling/text_edit.py` | 从原本地 `mvp/hj10/` 迁入，供两个后端复用唯一片段替换。 |
| 修改 | `hj10/llm.py` | 保留共用解析器，修正默认配置路径为仓库根目录的 `.env`。 |
| 修改 | `tooling/backends/repo.py` | 保留 `replace_text`、共享截止时间、失败恢复、日志与补丁冻结。 |
| 修改 | `tooling/backends/toy.py` | 接回共用文本替换，保留 Charles 的完成条件配置。 |
| 修改 | `tooling/tests/test_repo_backend.py` | 迁入增强版工具测试，同步修改三个 mock 目标的模块路径。 |
| 修改 | `mvp/tests/test_mvp.py` | 增加默认配置加载路径的离线回归检查。 |
| 修改 | `experiments/sphinx_7462/README.md` | 合并原有基线说明，更新共享工具、模型适配器和测试命令的路径。 |
| 修改 | `.github/workflows/check.yml` | 在运行工具测试前安装 pytest。 |
| 修改 | `CHANGELOG.md` | 记录本次同步、逐文件改动和验证结果。 |

## 2026-11-06 加入 Sphinx 7462 仓库工具和独立评测

`hxy` · 已提交 · [分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/codex/sphinx-7462-tools/) · [工具说明](experiments/sphinx_7462/README.md)

验证通过 39 项工具测试和 36 项教学 MVP 测试。原始代码通过 0/2 项修复检查，参考补丁通过 2/2 项，两者均通过 49/49 项回归检查。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `experiments/__init__.py` | 将实验代码声明为独立的 Python 包。 |
| 新增 | `experiments/sphinx_7462/__init__.py` | 声明 Sphinx 7462 实验子包，供工具与测试导入。 |
| 新增 | `experiments/sphinx_7462/prepare.py` | 校验固定源码归档，创建干净工作区并写入任务输入。 |
| 新增 | `experiments/sphinx_7462/tools.py` | 提供列文件、搜索、读取、打补丁和运行可见测试的操作，记录轨迹并导出补丁。 |
| 新增 | `experiments/sphinx_7462/evaluate.py` | 在独立副本应用候选补丁和验收测试，输出评测结果。 |
| 新增 | `experiments/sphinx_7462/grading.py` | 对照 pytest 日志与 JUnit，计算修复检查和回归检查的结果。 |
| 新增 | `experiments/sphinx_7462/requirements-windows.txt` | 固定 Windows 真题校准使用的依赖版本。 |
| 新增 | `experiments/sphinx_7462/tests/test_prepare.py` | 检查源码校验、工作区准备和输入字段隔离。 |
| 新增 | `experiments/sphinx_7462/tests/test_tools.py` | 检查工具操作、路径限制、动作预算和补丁导出。 |
| 新增 | `experiments/sphinx_7462/tests/test_evaluate.py` | 检查独立评测流程与结果判定。 |
| 新增 | `experiments/sphinx_7462/README.md` | 说明工具用途、测试命令和真题校准步骤。 |
| 新增 | `CHANGELOG.md` | 集中记录每次更新和逐文件变更。 |
| 修改 | `README.md` | 加入 Sphinx 工具说明和更新记录的入口。 |
| 修改 | `.github/workflows/check.yml` | 在 Windows 和 Ubuntu 的 CI 中增加 Sphinx 工具测试。 |

## 2026-11-03 C1 教学演示接入真实模型

Charles · 已合并 · [cbab227](https://github.com/wsnjxfy/repo-maintenance-agent/commit/cbab227ddfd70c98ef30553c36bbe3ad58930e88)

真实模型在同一教学任务上连续成功三次。文件清单以合并前的主分支为基准。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `.env.example` | 提供模型端点、模型名、API 密钥和计费参数的配置样例。 |
| 新增 | `mvp/hj10/llm.py` | 接入 OpenAI 兼容端点，构建 prompt v2，解析模型动作并记录 API 调用。 |
| 修改 | `mvp/hj10/agent.py` | 将模型用量写入轨迹，允许策略根据工具报错修正，连续报错达到上限后停止。 |
| 修改 | `mvp/hj10/tools.py` | 集中维护工具定义，统一工具派发、提示词工具表和报告标签的来源。 |
| 修改 | `mvp/hj10/report.py` | 将工具目录中的显示标签写入报告数据。 |
| 修改 | `mvp/hj10/report_template.html` | 读取报告数据里的工具标签，兼容旧报告。 |
| 修改 | `mvp/run_demo.py` | 加入真实模型入口，汇总调用数、token、费用与调用日志。 |
| 修改 | `mvp/tests/test_mvp.py` | 补充模型输出解析、工具参数、失败恢复和接口一致性测试。 |
| 修改 | `.gitignore` | 排除本地编辑器配置目录。 |
| 修改 | `HJ10_plan_and_tasks.md` | 更新 C0 环境状态、C1 验收结果和后续任务。 |
| 修改 | `README.md` | 加入真实模型配置、运行命令与结果说明。 |
| 修改 | `docs/interfaces.md` | 记录提示词的版本规则、每步一个动作的约定和多余动作的轨迹字段。 |
| 修改 | `docs/progress.md` | 记录三次真实模型运行的结果、调用开销和待解决问题。 |

## 2026-11-02 新增项目计划和接口约定

Charles · 已提交 · [5e40f22](https://github.com/wsnjxfy/repo-maintenance-agent/commit/5e40f22817fef06e0c92878865527190e2066fd8)

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `HJ10_plan_and_tasks.md` | 拆分 C0–C4 的任务和验收条件，整理后续实验计划。 |
| 新增 | `docs/interfaces.md` | 约定 Agent 动作、工具目录、轨迹和运行摘要的数据格式。 |
| 新增 | `docs/progress.md` | 记录首次真实模型运行、当前进度和后续风险。 |

## 2026-10-11 首版 HJ10 教学 MVP

wsnjxfy · 已提交 · [2e17fb4](https://github.com/wsnjxfy/repo-maintenance-agent/commit/2e17fb4301ce5ebb48f086a3733c1291b67d7d6f)

用预设策略演示从阅读仓库、修改多个文件到测试失败后重试的流程。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `mvp/run_demo.py` | 创建教学仓库副本，运行 Agent、独立验收并生成报告。 |
| 新增 | `mvp/hj10/__init__.py` | 声明教学 MVP 的 Python 包。 |
| 新增 | `mvp/hj10/agent.py` | 定义动作和策略接口，控制工具执行、步数和停止条件。 |
| 新增 | `mvp/hj10/policy.py` | 提供演示用的预设策略，按测试结果展示失败恢复。 |
| 新增 | `mvp/hj10/tools.py` | 实现仓库结构分析、符号查找、文本修改和可见测试操作。 |
| 新增 | `mvp/hj10/report.py` | 将运行摘要与动作轨迹写入离线报告。 |
| 新增 | `mvp/hj10/report_template.html` | 展示每一步动作、测试结果和补丁。 |
| 新增 | `mvp/test_runner.py` | 执行指定的 unittest 测试并输出逐项结果。 |
| 新增 | `mvp/fixtures/timeout_demo/cli.py` | 提供教学任务的集成入口，串联配置解析和请求构造。 |
| 新增 | `mvp/fixtures/timeout_demo/client.py` | 构造带超时参数的教学请求。 |
| 新增 | `mvp/fixtures/timeout_demo/config.py` | 提供超时解析入口，初始实现固定返回默认值，作为教学修复起点。 |
| 新增 | `mvp/fixtures/timeout_demo/tests/test_visible.py` | 提供策略可运行的超时任务测试。 |
| 新增 | `mvp/evaluation/hidden_timeout_tests.py` | 在教学流程结束后单独检查任务需求和回归。 |
| 新增 | `mvp/tests/test_mvp.py` | 测试工具、控制流程和报告生成。 |
| 新增 | `run-demo.ps1` | 在 PowerShell 中定位可用 Python 并启动演示。 |
| 新增 | `.github/workflows/check.yml` | 在 Windows 和 Ubuntu 上自动执行教学测试和演示。 |
| 新增 | `.gitignore` | 排除本地运行产物和 Python 缓存。 |
| 新增 | `.gitattributes` | 统一文本换行格式，避免跨平台出现无关差异。 |
| 新增 | `README.md` | 介绍教学 MVP，并给出运行和测试命令。 |
| 新增 | `docs/mvp-decisions.md` | 记录教学范围、失败恢复设计和后续验证方向。 |
| 新增 | `HJ10-原始项目提示.md` | 保存课程的 HJ10 原始题面。 |
| 新增 | `HJ10-项目理解与技术路径.md` | 整理项目背景、基本概念和技术路径。 |
