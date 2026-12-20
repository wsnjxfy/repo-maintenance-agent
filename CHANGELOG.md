# 项目更新记录

每次更新单独一节，最新的放在最上面。新增记录署名统一填 `hxy`。每个文件单独一行，用仓库相对路径，写清是新增、修改还是删除，以及它在这次更新中的作用。提交或合并后补上链接。实验过程见[进度记录](docs/progress.md)。

## 2026-12-19 归档 phased v27 与 dev 实验

`hxy` · [分支记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

在远程 v11 基础上归档下方 v12 至 v27 的累计变更。DeepSeek Flash 在 extended-repair 档下首轮独立验收 7/8，Sphinx 因 HTTP 402 中断，单独重跑后达 8/8。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | [实验报告](docs/dev-v27/README.md) | 逐题验收与统计口径 |
| 新增 | [实验记录](docs/dev-v27/results.json) | 八题结果、费用及中断记录 |
| 新增 | [冻结清单](docs/dev-v27/freeze.json) | 版本、预算、源码哈希 |
| 修改 | [测试笔记](notes/testing.md) | 归档验证说明 |

## 2026-12-18 phased v27 反例后的定向修正与调用方复核

`hxy` · 本地调整

阶段提示 v35，baseline v13。三套工程单测共 457 项通过。三个无历史子 Agent 独立模拟各一题，
SymPy、Requests、Pylint 冻结候选在项目原有对应验收环境均通过。未请求真实模型。
用历史校准 VM 复核 v26 的原始 Requests 和 Pylint 候选，两题也均通过。
详见 `runs/v27-18/离线报告.md`，保留 Windows 初判记录。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/workflow.py` | 多轮上限、反例改进量、限次查阅、上层补读和改进候选检查点 |
| 修改 | `agent_core/consumer.py` | 在本轮新读源码中重新确认父类调用及结果使用位置 |
| 修改 | `agent_core/llm.py` | 阶段提示升至 v35 |
| 修改 | `scripts/run_task.py` | 增加 extended-repair 档 |
| 修改 | `experiments/repo_split/task.py` | 在高动作配额的 dev 协议安装受保护的补充样例 |
| 新增 | `experiments/repo_split/fixtures/binary_body.py` | 离线复现二进制 PUT 请求构造 |
| 新增 | `experiments/repo_split/fixtures/binary_variants.py` | 复核二进制、文本、参数、流和表单等边界 |
| 新增 | `experiments/repo_split/fixtures/recursive_variants.py` | 检查递归发现与相邻路径 |
| 新增 | `agent_core/tests/test_phased_v27.py` | 验证轮次上限、证据失效、补读和交回复测 |
| 新增 | `experiments/repo_split/tests/test_repair_probes.py` | 检查样例权限、档位边界和禁止覆盖 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 验证新提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 验证新工作流修订号 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 验证工作流版本 |
| 修改 | `notes/testing.md` | 记录新配额、定向验证和离线 VM 口径 |
| 修改 | `CHANGELOG.md` | 记录实现和实验结论 |

## 2026-12-18 phased v26 首验调度与可选长时限

`hxy` · 本地调整

阶段提示 v34，baseline v13。基于 v25 真实运行中变体反馈过晚的问题，按已读证据和剩余时间安排写入及验证。
保留原有档位，新增 extended-long。两套工程单测 435 项通过。仅在 SymPy 20438 上进行一次全新子 Agent 模拟，
主复现 2/2、公开变体 18/18、回归 2/2，冻结候选的独立验收有效，需求 2/2、回归 93/93。未调用真实模型。
真实运行与模拟的差别及验证范围见 `runs/v26-18/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/workflow.py` | 证据就绪后收紧定位，给修正和复测预留时间，记录变体余额与反馈时点 |
| 修改 | `agent_core/llm.py` | 阶段提示版本更新到 v34 |
| 修改 | `scripts/run_task.py` | 增加 extended-long 档和分开的请求、公开测试时限参数 |
| 新增 | `agent_core/tests/test_phased_v26.py` | 合成时钟覆盖定位、首验、超时回退、限时修正及验收顺序 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对阶段提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对工作流修订号 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流版本 |
| 修改 | `web/tests/test_run_task.py` | 验证时限参数、覆盖顺序及错误输入 |
| 修改 | `notes/testing.md` | 记录 v25 失败的时间条件和 v26 两种扩展档的复核办法 |
| 修改 | `CHANGELOG.md` | 记录本次改动和验证结论 |

## 2026-12-18 phased v25 分派补读、提前反馈与函数名称检查

`hxy` · 本地调整

阶段提示 v33，baseline v13。原预算保留，另提供扩展档。五套工程单测共 546 项通过。
仅 SymPy 20438 做了一次扩展档无历史子 Agent 模拟。主复现 2/2、题面派生变体 18/18、
公开回归 2/2，冻结后本地独立判分有效，需求 2/2、回归 93/93。未调用 DeepSeek。
实验边界、触发记录和原机 v24 公开失败的说明见 `runs/v25-18/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/repair.py` | 从已观察的唯一可读处理器线索构造定向读取 |
| 修改 | `agent_core/workflow.py` | 串联分派搜索、提前验证、反例展示、名称纠错和扩展配额 |
| 修改 | `agent_core/challenge.py` | 保留公开异常和有权限的首尾调用位置 |
| 修改 | `agent_core/llm.py` | 阶段提示版本升至 v33 |
| 修改 | `tools/handlers.py` | 前三条失败外保留首个完整非断言异常 |
| 修改 | `tools/python_review.py` | 使用函数符号表检查新增未绑定调用和类型参数 |
| 修改 | `runtime/session.py` | 将工作流名称检查开关传给编辑复核 |
| 修改 | `tools/specs.py` | 更新五种编辑工具与公开测试版本 |
| 修改 | `scripts/run_task.py` | 增加 standard 和 extended 可选预算，保留显式参数优先级 |
| 新增 | `agent_core/tests/test_phased_v25.py` | 验证分派链、歧义、余量、名称作用域和反例反馈 |
| 修改 | `agent_core/tests/test_phased_v24.py` | 在提前首验窗口验证失败补丁仍有两次续写机会 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对阶段提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对工作流修订号 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流与公开测试版本 |
| 修改 | `tools/tests/test_versions.py` | 同步工具版本契约 |
| 修改 | `tools/tests/test_visible_tests.py` | 检查多项断言后出现的异常仍可见 |
| 修改 | `mvp/tests/test_demo.py` | 更新演示环境工具快照 |
| 修改 | `web/tests/test_run_task.py` | 验证 CLI 配额、覆盖优先级及 baseline 隔离 |
| 修改 | `notes/testing.md` | 记录复核目标、两档上限和验证命令 |
| 修改 | `CHANGELOG.md` | 记录本次变更与实验口径 |

## 2026-12-18 phased v24 修正阶段编译检查与多文件续写

`hxy` · 本地调整

阶段提示 v32。八套离线单测 585 项通过。SymPy 无历史模拟独立 2/2、回归 93/93。
真实 v23 故障、六组回放与旧断言差异见 `runs/v24-18/离线报告.md`。没有 v24 真实成绩。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/workflow.py` | 复测前纠正编译错误，按预算续写失败的多文件补丁，核对混合分派上层 |
| 修改 | `agent_core/challenge.py` | 提取已读的失败补丁路径和受损签名片段 |
| 修改 | `agent_core/llm.py` | 更新阶段提示版本 |
| 修改 | `runtime/session.py` | 将静态发现与写入后的源码摘要关联 |
| 修改 | `runtime/candidates.py` | 同一公开目标导入失败且静态诊断一致时，保护非空已测补丁 |
| 修改 | `run.py` | 传递语法错误回选开关 |
| 新增 | `agent_core/tests/test_phased_v24.py` | 覆盖修正阶段、预算、权限、分文件写入与上层复核 |
| 新增 | `runtime/tests/test_syntax_checkpoint.py` | 验证编译诊断、公开命令、文件身份与回选结果 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核验提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核验阶段版本 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核验工作流编号 |
| 修改 | `notes/testing.md` | 补充编译错误和多文件恢复复核方法 |
| 修改 | `CHANGELOG.md` | 记录本次本地开发 |

## 2026-12-18 phased v23 写后证据与反例修正

`hxy` · 本地调整

阶段提示 v31。572 项离线单元测试通过。SymPy 无历史模拟独立 2/2、回归 93/93。
两条历史轨迹、受控复放及旧断言差异见 `runs/v23-17/离线报告.md`。没有新增真实成绩。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/challenge.py` | 保留可核实的写后片段、识别重复注册、提取公开反例调用位置 |
| 修改 | `agent_core/workflow.py` | 提供有预算约束的公开模板补读、修正前回归和相关文件补修 |
| 修改 | `agent_core/llm.py` | 阶段提示版本 v31 |
| 修改 | `experiments/repo_split/fixtures/product_variants.py` | 检查同类未决关系及代入次序，增强断言反馈 |
| 修改 | `runtime/candidates.py` | 比较同一批公开目标、变体和回归均完成的候选 |
| 修改 | `runtime/session.py` | 传递变体与回归信息，无效观察使未完成的检查失效 |
| 修改 | `run.py` | 按工作流配置启用候选保护 |
| 新增 | `agent_core/tests/test_phased_v23.py` | 覆盖写后失效、权限、反例阅读和补修边界 |
| 新增 | `runtime/tests/test_variant_checkpoint.py` | 测试候选证据身份、完整性和防退步选择 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核验提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核验阶段版本 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核验工作流编号 |
| 修改 | `notes/testing.md` | 记录反例与候选保护的检查口径 |
| 修改 | `CHANGELOG.md` | 记录本次本地开发 |

## 2026-12-17 phased v22 多文件交接和反例复测

`hxy` · 本地调整

阶段提示 v30。保持 baseline v13、工具版本、总预算与独立评分。558 项离线单测通过。
真实记录对比、模拟求解与旧断言的差异见 `runs/v22-17/离线报告.md`。没有新增真实得分。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/workflow.py` | 为具备变体的任务预留写入与验证窗口，重显同版本原文，提前核对上层，允许两轮失败反馈，单独记录缺测 |
| 修改 | `agent_core/evidence.py` | 识别已见的同一分派函数与第三种类型的组合 |
| 修改 | `agent_core/llm.py` | 阶段提示版本 v30 |
| 修改 | `experiments/repo_split/fixtures/product_variants.py` | 检查有限表示、形状、基数边界和相邻类型下的比较一致性 |
| 修改 | `experiments/repo_split/fixtures/selector_variants.py` | 覆盖空选择和原有告警 |
| 新增 | `agent_core/tests/test_phased_v22.py` | 覆盖交接、权限、反例重试、复测和相邻分派识别 |
| 修改 | `agent_core/tests/test_phased_v21.py` | 关闭新增开关以保留旧额度与单次修正的断言 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核验提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核验阶段版本 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核验工作流编号 |
| 修改 | `notes/testing.md` | 写明反例、回归、旧候选、盲解与冻结验收的分层检查 |
| 修改 | `CHANGELOG.md` | 记录本次本地开发 |

## 2026-12-17 phased v21 跨阶段源码、证据识别与公开变体

`hxy` · 本地调整

phased 升级到 v21，提示 v29。baseline v13、repo-v2、单题总上限与独立判分保持不变。
546 项离线单元测试通过。八题回放与 132 组固定观察对照见 `runs/v21-17/离线报告.md`。
SymPy 和 scikit-learn 的修正由离线脚本续接，pytest 另选现有公开目标，无新增真实得分。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/evidence.py` | 按文件恢复关键原文，核对新增私有函数使用点 |
| 修改 | `agent_core/workflow.py` | 五项开关、分段识别、按任务放宽预算、变体反馈与复测 |
| 修改 | `agent_core/indexing.py` | 从唯一类定义文本追踪索引方法 |
| 修改 | `agent_core/llm.py` | v29 提示核对调用、分派和多文件验证 |
| 修改 | `experiments/repo_split/probes.py` | 从匹配的公开例子提取有界数字参数 |
| 修改 | `experiments/repo_split/task.py` | 将派生样例安装到受保护的 dev 测试位置 |
| 新增 | `experiments/repo_split/fixtures/product_variants.py` | 生成交换顺序、代入、子集和转换检查 |
| 新增 | `experiments/repo_split/fixtures/selector_variants.py` | 生成列顺序、选择宽度和数值变换对照 |
| 修改 | `run.py` | 单独传递变体验证目标 |
| 新增 | `agent_core/tests/test_phased_v21.py` | 覆盖五组机制、权限、失效、预算和验证恢复 |
| 新增 | `experiments/repo_split/tests/test_generated_cases.py` | 核验公开模板选取与输入约束 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核验提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核验阶段版本 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核验工作流编号 |
| 修改 | `agent_core/tests/test_phased_v12.py` | 用当前额度测试读取边界 |
| 修改 | `agent_core/tests/test_phased_v13.py` | 单独覆盖原修正额度 |
| 修改 | `agent_core/tests/test_phased_v16.py` | 区分动态补读与原编辑额度 |
| 修改 | `agent_core/tests/test_phased_v17.py` | 覆盖恢复后最后一次补读 |
| 修改 | `agent_core/tests/test_phased_v18.py` | 按生效额度测试读取耗尽 |
| 修改 | `agent_core/tests/test_phased_v19.py` | 检查原定位额度与动态编辑上限 |
| 修改 | `agent_core/tests/test_phased_v20.py` | 保留三次编辑触发复核的对照 |
| 修改 | `notes/testing.md` | 补充固定观察与独立变体的验证要求 |

## 2026-12-16 phased v20 提前返回、上层复核与双向分派检查

`hxy` · 本地调整

phased 升级到 v20，提示 v28。baseline v13、repo-v2、预算和判分规则保持不变。
复盘见 `runs/v20-plan-1216/优化方案.md`，离线验证见 `runs/v20-16/离线报告.md`。
518 项单测通过。SymPy 用脚本续接，pytest 原目标缺失，另核验有效公开文件。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/return_flow.py` | 识别未决对象提前返回，核对调用坐标、双向分派注册和布尔聚合 |
| 修改 | `agent_core/workflow.py` | 接入四项开关、上层复核和一次性注册提示，保留原验证额度 |
| 修改 | `agent_core/llm.py` | phased 提示标识调整到 v28 |
| 新增 | `agent_core/tests/test_phased_v20.py` | 24 项合成测试验证证据、歧义、权限和预算 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对 phased 提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对修订标识 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流版本 |
| 修改 | `notes/testing.md` | 登记八版对照和公开样例验证范围 |
| 修改 | `CHANGELOG.md` | 记录本次开发与验证结果 |

## 2026-12-16 phased v19 跨文件分派、未决路径复核、索引方法定位和修正后名称检查

署名为 hxy。本地开发，未提交。phased v19 使用提示 v27，保留 baseline v13、
repo-v2、预算和评分标准。复盘见 `runs/v19-plan-1216/优化方案.md`，
验证见 `runs/v19-16/离线报告.md`。八套 494 项通过。两题在新增决策处使用脚本，
离线公开结果不计入独立解决率。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/revision.py` | 核对单文件在多文件补丁和后续编辑中的当前内容，识别辅助函数与对向调用 |
| 新增 | `agent_core/indexing.py` | 解析公开索引操作并在已确认的包内查找唯一方法定义 |
| 修改 | `agent_core/workflow.py` | 管理四项开关、上层和名称复核、定位额度及按原参数复测 |
| 修改 | `agent_core/llm.py` | phased 提示标识调整到 v27 |
| 新增 | `agent_core/tests/test_phased_v19.py` | 23 项合成测试覆盖证据、权限、失效、拒绝及预算 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 验证 phased 提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 验证修订标识 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 验证工作流版本号 |
| 修改 | `notes/testing.md` | 登记七版对照和公开回放边界 |
| 修改 | `CHANGELOG.md` | 记录本轮修改及验证范围 |

## 2026-12-16 phased v18 上层调用、迭代输入、同文警告和类型异常复核

`hxy` · 本地调整

phased 升级到 v18，提示 v26。沿用 baseline v13、repo-v2、预算和判分规则。
复盘见 `runs/v18-plan-1216/优化方案.md`，离线验证见 `runs/v18-16/离线报告.md`。
八套 471 项测试通过，六版 48 条历史轨迹做六组对照。新增决策的脚本续接与自主成绩分开记录。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/boundaries.py` | 提取上层调用片段，检查新迭代方法、缺键处理和公开类型异常 |
| 修改 | `agent_core/consumer.py` | 在未定位分派对时单独核实同一调用链上的重复运算 |
| 修改 | `agent_core/workflow.py` | 接入四项独立开关，沿用阅读、修正和验证额度 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本为 v26 |
| 新增 | `agent_core/tests/test_phased_v18.py` | 22 项合成用例覆盖触发、歧义、权限、过期证据和预算 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对 phased 提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对修订标识 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流版本 |
| 修改 | `notes/testing.md` | 登记六版对照和公开回放验证要求 |
| 修改 | `CHANGELOG.md` | 记录本次开发和验证范围 |

## 2026-12-16 phased v17 调用来源核对、警告后异常修正与首写证据保留

`hxy` · 本地调整

phased 升级到 v17，提示 v25。保留 baseline v13、repo-v2、原预算、工具版本与评分。
本机复盘见 `runs/v17-plan-1215/优化方案.md`，离线验证见 `runs/v17-15/离线报告.md`。
共 449 项单测、200 组冻结对照和八题公开回放。新增 Sphinx 修正动作由脚本提供，未测真实解题率。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/qualified.py` | 在完整已读 Python 文件中核对导入与限定调用，关联公开模块异常 |
| 修改 | `agent_core/workflow.py` | 接入三个开关，重读确认异常调用，保留首写线索与复测预留 |
| 修改 | `agent_core/agent.py` | 传递并记录特定超时恢复后的首写上限 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本，沿用原截断重试和预算检查 |
| 新增 | `agent_core/tests/test_phased_v17.py` | 增加 20 项合成公开故障和假传输测试 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `notes/testing.md` | 记录五版对照、首写恢复和脚本续接的检查要求 |
| 修改 | `CHANGELOG.md` | 登记 v17 变更和验证范围 |

## 2026-12-15 phased v16 上层补读、请求恢复与辅助函数复核

`hxy` · 本地调整

phased 升级到 v16，提示 v24。公开混合故障存在重算和后续运算时，可使用一次已有补读额度读取上层。
恢复请求重新核实未消费的证据。复核新增混合分派调用的辅助函数和未决路径。
保持 baseline v13、repo-v2、原预算、评分和工具版本。
本机复盘及验证记录见 `runs/v16-plan-1215/优化方案.md`、`runs/v16-15/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/consumer.py` | 分开核实内层重算与当前上层用途，支持写入分派后的再次校验 |
| 修改 | `agent_core/repair.py` | 识别直接转发与下标包装，单独记录同次写入的辅助函数的返回类型 |
| 修改 | `agent_core/workflow.py` | 接入三个开关，限制补读、恢复和验证前复核，保留验证额度 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本为 v24 |
| 新增 | `agent_core/tests/test_phased_v16.py` | 覆盖一次补读、证据恢复、复核、失效、预算和修正后验证等 20 项 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新工作流修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `notes/testing.md` | 记录四版轨迹和恢复证据的验证要求 |
| 修改 | `CHANGELOG.md` | 登记 v16 变更及离线验证范围 |

## 2026-12-15 phased v15 未决结果的后续调用与公开示例覆盖

`hxy` · 本地调整

phased 升级到 v15，提示 v23。对已确认的混合故障，沿可见源码核对重算、下游调用以及上层是否继续处理。
允许在原预算内暂缓一次只保护单行的初次编辑。对照题面操作和公开复现，跟踪剩余断言。
保持 baseline v13、repo-v2、原预算、评分和工具版本。八套单测共 409 项通过。
本机复盘与离线报告见 `runs/v15-plan-1215/优化方案.md`、`runs/v15-15/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 新增 | `agent_core/consumer.py` | 从已读函数片段识别后续运算、上层调用、局部条件及示例操作 |
| 修改 | `agent_core/workflow.py` | 接入三个独立开关和一次性复核，保留验证预算，记录提示与剩余断言 |
| 修改 | `agent_core/agent.py` | 将当前决策可见的题面交给工作流做静态比对 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本为 v23 |
| 新增 | `agent_core/tests/test_phased_v15.py` | 覆盖二次使用、重绑定、权限、三种编辑、余额不足及示例覆盖等 18 项 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新工作流修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `notes/testing.md` | 记录三批轨迹、五组对照和续接验证要求 |
| 修改 | `CHANGELOG.md` | 登记 v15 变更和离线验证范围 |

## 2026-12-15 phased v14 返回分支、混合分派与装饰器名称检查

`hxy` · 本地调整

phased 升级到 v14，提示 v22。复用当前源码补读和下一次编辑决策，静态检查沿用一次定向修正机会。
保持 baseline v13、repo-v2、原预算与独立评分规则。八套单测 391 项通过。
五组消融和公开回放见本机 `runs/v14-15/离线报告.md`，脚本续接单列。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/repair.py` | 识别容器切换及两个出口的接口依赖，区分混合分派的比较、真假与未决返回 |
| 修改 | `agent_core/workflow.py` | 增加三个开关，校验可见性与证据时效，提示复核并保留未复核标记 |
| 修改 | `agent_core/agent.py` | 仅在已有决策返回动作后记录提示使用步骤 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本 |
| 修改 | `tools/python_review.py` | 检查新增模块级装饰器直接参数中的未绑定名称 |
| 修改 | `runtime/session.py` | 把装饰器检查开关传给编辑快照检查 |
| 修改 | `tools/specs.py` | 将五个受编辑检查影响的工具版本提升至 2 |
| 新增 | `agent_core/tests/test_phased_v14.py` | 覆盖分支、分派、重绑定、权限、失效、预算和静态复核调度 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新工作流修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `tools/tests/test_python_review.py` | 验证名称差分、作用域、别名、动态绑定与修正 |
| 修改 | `tools/tests/test_versions.py` | 校验工具版本快照 |
| 修改 | `runtime/tests/test_workflow_session.py` | 验证开关、实际编辑观察及动作计数 |
| 修改 | `mvp/tests/test_demo.py` | 更新替换工具的版本断言 |
| 修改 | `notes/testing.md` | 记录三个开关、五组对照和回放分叉的验证要求 |
| 修改 | `CHANGELOG.md` | 登记 v14 变更和离线验证范围 |

## 2026-12-15 phased v13 修正阶段的证据保留与混合分派检查

`hxy` · 本地调整

phased 升级到 v13，提示 v21。公开测试部分修复后，保留仍可核实的调用位置、接收对象变化和未决返回。
对实际写入的混合分派做静态记录，未证明的路径保持未验证，不增加强制重试。
原有预算、工具集、候选选择和独立评分规则保持不变。八套离线单测 371 项通过。
实验记录见本机 `runs/v13-15/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/repair.py` | 比对剩余异常、核实当前源码，识别新混合分派及显式返回 |
| 修改 | `agent_core/workflow.py` | 在修正阶段提供证据，独立记录已写入的混合分派检查结果 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本，保留 baseline v13 |
| 新增 | `agent_core/tests/test_phased_v13.py` | 覆盖证据失效、权限、预算、开关和三种编辑形式 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `notes/testing.md` | 记录修正阶段证据与消融验证方法 |
| 修改 | `CHANGELOG.md` | 登记 v13 变更及离线验证范围 |

## 2026-12-15 phased v12 上层调用点与未决分派复核

`hxy` · 本地调整

phased 升级到 v12，提示 v20。公开混合失败已查到成对分派时，提示补读同名上层调用点，
结合相邻规则中实际读到的未决返回复核适用范围。保留原预算、验证顺序和候选选择。
八套离线单测 359 项通过。用 v11 冻结响应回放八题，公开测试记录和候选补丁均与归档一致。
本轮未测量 v12 自主解决率。离线报告在本机 `runs/v12-15/离线报告.md`。

| 变更 | 文件 | 作用 |
|---|---|---|
| 修改 | `agent_core/repair.py` | 从已核实的公开栈和相邻同名分派提取上层位置与未决分支 |
| 修改 | `agent_core/workflow.py` | 增加两个可独立关闭的提示，记录补读证据和新增行数 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示版本，保留 baseline v13 |
| 新增 | `agent_core/tests/test_phased_v12.py` | 覆盖触发、歧义、权限、失效、预算和开关 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对提示版本 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对修订标识 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流版本 |
| 修改 | `notes/testing.md` | 记录未决输入和回放对照的验证方法 |
| 修改 | `CHANGELOG.md` | 记录 v12 改动与离线结果 |

## 2026-12-15 phased v11 参数化失败重试与异常调用方复核

`hxy` · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

`--workflow phased` 启用 v11 与提示 v19，baseline 保持 v13。沿用 v10 预算和公开目标。
连续三次执行确认整组断言重现时，复查最后一次修改的上游。公开基线同时包含断言和
属性异常时，先查消费者，再按已读分派规则检查相关类型。具体修改仍由决策器给出。
已读专用规则后，原样重发同一提案需要新源码证据或源码版本变化。
八套工程测试共 352 项通过。Pylint 和 SymPy 的离线对照包含脚本续接，仅用于验证流程。
本次在 [phased v9](https://github.com/wsnjxfy/repo-maintenance-agent/commit/ec94beb5060e68eef96bfa747827fc705411972f) 上一并发布下方的 v10 和 v11 变更。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `agent_core/diagnostics.py` | 从完整诊断提取同一参数化测试的一致失败证据 |
| 修改 | `contracts/public_cases.py` | 按公开用例与失败标题一一对应分离异常栈，保留单例接口 |
| 修改 | `agent_core/repair.py` | 检查缺少方法的调用方、相邻二元分派及跨文件方法扩展 |
| 修改 | `agent_core/workflow.py` | 调度复读、第二轮和同目标复测，统一补丁参数反馈并记录证据 |
| 修改 | `agent_core/llm.py` | 升级 phased 提示，明确 note 位置与补丁格式 |
| 新增 | `agent_core/tests/test_phased_v11.py` | 覆盖参数组、混合栈、分派定位、额度与误触发边界 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 更新提示版本断言 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 更新修订标识断言 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流版本断言 |
| 修改 | `notes/testing.md` | 记录 v10 两类失败的复核方法和证据隔离要求 |
| 修改 | `CHANGELOG.md` | 记录 v11 变更范围与验证口径 |

## 2026-12-14 phased v10 异常栈补读、部分候选保护与读取预算

`hxy` · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

显式选择 `--workflow phased` 时启用 v10 和提示 v18，baseline 提示沿用 v13。
保持原实验预算、每轮一次源码补读和最多两轮修正。八道 dev 题只用 v9 冻结响应做离线验证。
七道历史成功题导出的补丁与 v9 一致。SymPy 另有脚本续接和两条失败对照，未进行新独立判分。
本机 `runs/v10-14/` 保存回放、请求对照和验收清单。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `contracts/public_cases.py` | 统一校验公开部分修复、JUnit 记录、pytest 短栈和改动文件中的新异常帧。 |
| 修改 | `agent_core/repair.py` | 复用公开证据比较，限定首次补读未知源码时的行号范围。 |
| 修改 | `agent_core/workflow.py` | 加入定向补读、新异常重定位和普通定位阶段的分档输出上限，记录 v10 决策。 |
| 修改 | `agent_core/agent.py` | 按请求前的工具菜单和历史传入输出上限与紧凑提示开关。 |
| 修改 | `agent_core/llm.py` | 精简工具说明和重复笔记，限制查阅输出，截断时复核完整重试预算。 |
| 修改 | `runtime/candidates.py` | 对已测部分修复引入新异常的情况保留原候选及被拒补丁。 |
| 修改 | `runtime/session.py` | 传递部分候选保护开关。 |
| 修改 | `run.py` | 在使用公开行为探针且启用候选保护时接入新判据。 |
| 修改 | `tools/specs.py` | 将完成工具版本升至 3，标记候选导出语义变化。 |
| 修改 | `tools/tests/test_versions.py` | 核对完成工具版本。 |
| 修改 | `mvp/tests/test_demo.py` | 核对演示任务的完成工具版本快照。 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 检查工作流版本 10。 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对提示版本及分档请求下超时预留的精确值。 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对继承的公开探针和恢复路径。 |
| 新增 | `agent_core/tests/test_phased_v10.py` | 覆盖异常证据、路径和配额、第二轮边界、请求截断与笔记压缩。 |
| 修改 | `runtime/tests/test_candidates.py` | 检查部分修复的候选回选、关闭开关和完整通过后的导出。 |
| 修改 | `notes/testing.md` | 记录开关、离线复核方法和结论边界。 |
| 修改 | `CHANGELOG.md` | 记录本轮工程变更。 |

## 2026-12-14 归档 phased v9

`hxy` · [hxy 分支提交记录](https://github.com/wsnjxfy/repo-maintenance-agent/commits/hxy/)

本次归档基于 [phased v4](https://github.com/wsnjxfy/repo-maintenance-agent/commit/f3df1a6730410591604e2d4b4e6a92c11b7fc8cf)，包含下方各阶段的累计变更。
显式选择 `--workflow phased` 启用 v9。91 个运行文件与本次实跑快照逐字节一致。
原预算下 8 道 dev 题各运行一次，独立验收确认解决 7 题，保住 v8-C 的 6 题并恢复 Sphinx。
SymPy 的独立验收无效。用量与判分口径见[测试笔记](notes/testing.md)。

| 变更 | 文件 | 用途 |
| --- | --- | --- |
| 修改 | `experiments/sphinx_7462/prepare.py` | 为 Windows 上大型源码副本初始化 Git 留足时间，保留单题总时限。 |
| 修改 | `experiments/repo_split/fixtures/pylint_recursive_ignore.py` | 保留实跑版本的文件末尾空行，使公开样例哈希一致。 |
| 修改 | `notes/testing.md` | 汇总 v9 的真实 dev 成绩、实验设置和验收限制。 |
| 修改 | `CHANGELOG.md` | 保留 v4 记录并汇总其后各阶段的变更。 |

## 2026-12-13 phased v9 诊断重定位、部分修复与空白回复恢复

`hxy` · 本地调整

显式选择 `--workflow phased` 时使用 v9、提示 v17。默认 baseline 保留 v13。
沿用原实验预算和最多两轮修正，新增的空白恢复与超时、连接中断共用一次机会。
离线证据和对照保存在本机 `runs/v9-13/`，两道重点题的续接动作单独标注。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `contracts/public_cases.py` | 定义完整公开失败集合与退出码断言丢失警告的判定条件。 |
| 新增 | `agent_core/repair.py` | 比较部分修复的剩余失败，识别启动钩子和显式警告过滤编辑。 |
| 修改 | `agent_core/workflow.py` | 优先重读未修改的警告发出位置，保留原始诊断，记录部分修复并限制第二轮。 |
| 修改 | `agent_core/agent.py` | 传递上下文压缩和空白恢复开关，中断决策不派发工具。 |
| 修改 | `agent_core/context.py` | 紧凑显示编号源码、搜索匹配和公开测试结果。 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示，分类连续空白，使用已有解析纠错和请求日志。 |
| 修改 | `runtime/candidates.py` | 对同一返回码断言丢失警告的情况保留先前可诊断的实测版本。 |
| 修改 | `runtime/session.py` | 将诊断保护开关接入候选导出。 |
| 修改 | `run.py` | 接入保护开关并记录所有恢复类型共用的上限。 |
| 修改 | `tools/specs.py` | 更新完成工具版本至 2，反映警告消失时的候选选择变化。 |
| 修改 | `tools/tests/test_versions.py` | 更新完成工具快照断言。 |
| 修改 | `mvp/tests/test_demo.py` | 核对演示流程的完成工具版本。 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 核对工作流版本 9。 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对 phased 提示版本 v17。 |
| 修改 | `agent_core/tests/test_phased_v8c.py` | 核对继承的行为探针与恢复分支在 v9 下运行。 |
| 新增 | `agent_core/tests/test_phased_v9.py` | 测试重定位、警告拦截、部分修复、空白响应、恢复边界和源码显示。 |
| 修改 | `runtime/tests/test_candidates.py` | 核对警告丢失后选取最新可诊断版本并保留原始补丁。 |
| 修改 | `notes/testing.md` | 记录 v9 开关、离线复核与资源比较方法。 |
| 修改 | `CHANGELOG.md` | 记录本轮工程变更。 |

## 2026-12-13 phased v8-C 题面复现、失败候选保护与请求恢复

`hxy` · 本地调整

显式选择 `--workflow phased` 时使用 v8-C、提示 v16。默认 baseline 保留 v13。
沿用每题原预算，连接中断与超时共用一次恢复。离线运行中的修正由脚本提供，
只用于检验控制流程和公开测试的区分能力。详细轨迹和验收记录保存在本机 `runs/c8-13/`。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `agent_core/agent.py` | 记录中断决策，传递恢复类型和开关，阻止中断步骤派发动作。 |
| 修改 | `agent_core/http_worker.py` | 分类处理嵌套超时、临时连接错误及不应重试的错误。 |
| 修改 | `agent_core/llm.py` | 更新 phased 提示和请求日志，发送前按剩余额度试算恢复输出上限。 |
| 修改 | `agent_core/workflow.py` | 调度题面复现、同目标修正与公开回归，提示初始化顺序，统一恢复额度。 |
| 修改 | `agent_core/tests/test_phased_v8.py` | 核对新版提示和额度充足时的恢复上限。 |
| 新增 | `agent_core/tests/test_phased_v8c.py` | 检查请求错误类型、共享恢复、预留和行为验证边界。 |
| 修改 | `experiments/repo_split/task.py` | 为 dev 任务安装只读样例，排除测试补丁，关联公开回归目标。 |
| 新增 | `experiments/repo_split/probes.py` | 用题面中的公开操作选择审核过的样例，拒绝歧义。 |
| 新增 | `experiments/repo_split/fixtures/finite_product.py` | 分别检查有限集合的子集关系和等式化简。 |
| 新增 | `experiments/repo_split/fixtures/selector_dtypes.py` | 检查选择后的类型和取值，验证数值变换未受影响。 |
| 修改 | `experiments/repo_split/tests/test_visible_runtime.py` | 检查样例触发范围、保护规则、重复安装和输入隔离。 |
| 修改 | `run.py` | 接入公开检查与候选选择，记录版本、恢复上限和审计信息。 |
| 新增 | `runtime/candidates.py` | 用完整可比的公开用例识别退步，保存实测版本与被拒绝补丁。 |
| 修改 | `runtime/session.py` | 在测试前后核对工作区，显式完成和异常收尾使用同一选取规则。 |
| 新增 | `runtime/tests/test_candidates.py` | 验证非空回选、显式完成、证据不全和后续修改保护。 |
| 修改 | `tools/specs.py` | `finish` 版本升为 1，反映启用保护时的导出和审计变化。 |
| 修改 | `tools/tests/test_versions.py` | 更新工具版本快照断言。 |
| 修改 | `mvp/tests/test_demo.py` | 单独核对演示流程的完成工具版本。 |
| 修改 | `notes/testing.md` | 记录复核方法、消融开关和结果解释。 |
| 修改 | `CHANGELOG.md` | 记录本轮工程变更。 |

## 2026-12-13 phased v8-A 和 v8-B 请求恢复与上下文管理

`hxy` · 本地调整

显式选择 `--workflow phased` 时使用 v8、提示 v15。默认 baseline 保留 v13。
每题最多一次超时恢复，沿用原实验总预算。公开窄目标可以在模型移交当步执行。
回放中的历史响应和脚本续接只用于检查控制逻辑。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `agent_core/agent.py` | 向各阶段传递含未知预留的用量，单独记录超时决策、读取调整和实际工具派发。 |
| 修改 | `agent_core/workflow.py` | 增加恢复资格、验证预留和失败后验证逻辑，按可见行区间补读并接管唯一优先目标。 |
| 新增 | `agent_core/context.py` | 归并重复诊断，索引上下文中完整展示且尚未失效的源码行。 |
| 修改 | `agent_core/llm.py` | 构造紧凑题面和恢复上下文，将单次恢复与解析、传输重试分开。 |
| 修改 | `run.py` | 在 phased 摘要中记录每题的超时恢复次数上限。 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新版本断言，保留关闭同步验证接管时的旧移交对照。 |
| 新增 | `agent_core/tests/test_phased_v8.py` | 用假传输和合成工作区验证恢复、预算、重复读取、阶段控制和消融。 |
| 修改 | `notes/testing.md` | 记录 v8 的开关、失败处理、离线复核方法和证据边界。 |
| 修改 | `CHANGELOG.md` | 记录本轮工程变更。 |

## 2026-12-13 phased v7 公开故障复现、重新定位和编辑检查

`hxy` · 本地调整

显式选择 `--workflow phased` 时启用 v7。默认流程仍为 baseline。保留相同失败复测规则，
增加改前公开故障在修正异常后再次出现的判断。最多两轮修正，历史位置须补读后才成为
当前证据。静态检查只提示编辑新增的高置信问题。冻结动作回放用于验证调度，不能推断自主解题率。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 修改 | `agent_core/workflow.py` | 按公开基线、修订、目标、时限、用例和可用预算决定是否进入第二轮，记录检查与分支。 |
| 修改 | `agent_core/diagnostics.py` | 核对结构化失败、保存过期定位线索、调整位置、关联已读定义与调用。 |
| 修改 | `agent_core/agent.py` | 记录每步可用工具，区分验证移交、参数错误、动作拦截和工具错误。 |
| 修改 | `agent_core/llm.py` | 为 phased 提供按阶段过滤的 v14 提示，默认提示仍为 v13。 |
| 修改 | `run.py` | 接入策略开关、任务基线探测和提示版本记录。 |
| 修改 | `runtime/session.py` | 复用受可见性约束的编辑前后快照，随编辑返回增量检查结果。 |
| 新增 | `tools/python_review.py` | 使用标准库 AST 和符号表检查新增语法错误与未绑定属性根名称。 |
| 修改 | `tools/handlers.py` | 在展示截断前提取有限的公开诊断和用例集合摘要。 |
| 修改 | `tools/specs.py` | 可见测试工具升级到 v5，五个源码编辑工具升级到 v1。 |
| 修改 | `experiments/repo_split/task.py` | 配置公开复现、Django 初始化和原生扩展版本核对。 |
| 新增 | `experiments/repo_split/fixtures/sphinx_toctree.py` | 收录历史已校准的公开 HTML 构建复现。 |
| 新增 | `experiments/repo_split/fixtures/django_public_setup.py` | 用仓库自身测试设置初始化公开测试并核对源码导入。 |
| 修改 | `scripts/run_task.py` | 将选择的工作流传递给预检。 |
| 修改 | `tasks/registry.py` | phased 预检提前报告旧原生依赖包。 |
| 新增 | `agent_core/tests/test_phased_v7.py` | 覆盖第二轮正反例、重定位、阶段工具、编辑检查及余额边界。 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 更新工作流及可见测试工具版本断言。 |
| 修改 | `runtime/tests/test_workflow_session.py` | 校验增量问题跟踪、动作记账与默认观察兼容性。 |
| 新增 | `tools/tests/test_python_review.py` | 覆盖作用域、动态绑定、别名、语法和行号变化。 |
| 修改 | `tools/tests/test_visible_tests.py` | 验证嵌套错误提取早于展示截断。 |
| 新增 | `experiments/repo_split/tests/test_visible_runtime.py` | 检查公开夹具保护、排除规则及原生依赖版本。 |
| 修改 | `mvp/tests/test_demo.py` | 校验共享工具的新版本。 |
| 修改 | `notes/testing.md` | 记录离线验收与复现实验的区别。 |

## 2026-12-13 重复公开诊断触发第二轮修正

`hxy` · 本地调整

`--workflow phased` 升至 v6，默认仍为 baseline。修改源码后按原参数复测，
只有同一公开断言或警告再次出现且余额足够，才允许第二轮修正。重定位只查已读
源码，最多自动补读一次。两道 dev 题的编辑来自冻结轨迹，不是新模型解题结果。

| 变更 | 文件 | 这次改动的作用 |
|---|---|---|
| 新增 | `agent_core/diagnostics.py` | 归一化公开诊断、比较用例与关键值，按模板和相邻发出语句排序。 |
| 修改 | `agent_core/workflow.py` | 校验参数，保护补读与复测余额，调度第二轮并分轮记录实际执行情况。 |
| 修改 | `agent_core/agent.py` | 使用派发后的剩余额度，记录决策等待、拦截和工具时间。 |
| 新增 | `agent_core/http_worker.py` | 单次 HTTP 交换在可终止的独立进程内执行，凭据和请求体走标准输入。 |
| 修改 | `agent_core/llm.py` | 限制请求总时长，区分传输与格式重试，预留未知用量，阶段模式截断重试不放大输出上限。 |
| 修改 | `run.py` | 传递已启用的工具声明和费用检查，摘要区分尝试、已知用量与预留。 |
| 修改 | `experiments/repo_split/task.py` | 通过实例协议启用 Requests 2931 的公开回归节点优先调度。 |
| 修改 | `tools/handlers.py` | 保留多条公开警告，去除 pytest 附加的进程细节，标记截断。 |
| 修改 | `tools/specs.py` | 可见测试工具升级至 v4。 |
| 修改 | `agent_core/tests/test_phased_workflow.py` | 合成验证两轮上限、证据匹配、参数纠错、预算和既有改动冻结。 |
| 修改 | `agent_core/tests/test_llm.py` | 本机回环服务验证断体、认证、格式回退和慢分块断开。 |
| 修改 | `agent_core/tests/test_llm_budget.py` | 验证失败尝试保守计费、共享预算和截断上限。 |
| 修改 | `mvp/tests/test_demo.py` | 同步可见测试工具版本断言。 |
| 修改 | `notes/testing.md` | 记录离线回放方法、证据边界和 JUnit 截断误判。 |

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
