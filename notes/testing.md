# 测试与已知失败

## phased v11 离线复核

v10 的同组参数化断言在第一轮修正消除新异常后全部重现，单用例判据没有触发第二轮。
重放时须核对三次执行的目标、时限、用例集合、逐条诊断及已修改位置。拒绝集合漂移、
截断、夹杂其他异常、证据不全和余量不足的情况，第二轮仍只允许一次源码补读。

另一类失败在公开基线中同时出现断言和属性异常。检查栈帧能否与唯一失败块对应，
是否先读实际消费者、在跨文件添加同名方法前提示复查，以及正常分派修改能否继续。
覆盖同名歧义、越界路径、提示关闭、无效补丁和重复动作。使用八题冻结响应与实际公开
测试做离线对照，分列脚本续接与原响应。公开通过不证明独立验收通过，禁止反馈验收内容。

首次离线对照中，原样再次提交跨文件新增方法能绕过复核。对已经读到同型分派的情形，
核对同一源码版本下的重复编辑、无效或重复读取、真正补读及不同修改。用公开样例派生的
等价、缺项、多项与交换操作数检查比较语义，仅在回放结束后检查，结果不进入求解轨迹。

## phased v10 离线复核

v9 在一次部分修复后，模型申请读取公开异常栈中的调用点，修正阶段因尚未读过该文件而拒绝。
后续修改在相同失败用例上引入另一类异常。比较时须分别核对公开目标、时限、用例集合、
新栈帧和已测补丁。第一轮沿用一次源码补读，第二轮仍须预留修改和同目标复测。
对比有无可信栈帧、不可读路径、无效执行、重复异常及新异常。冻结的部分补丁只能用于回选，
不能将其当成完整通过。不要向求解端传递独立验收内容。

只回放 v9 的 dev 响应，实际运行公开测试，单独记录脚本续接与失败对照。
用相同请求核对紧凑提示，区分输入字节、估算、已报告用量和输出上限。
覆盖定位截断、重试余额不足、完整编辑、恢复请求和功能关闭。离线预算沿用 v9。

`--workflow phased` 对应 v10、提示 v18、`finish` 版本 3。baseline 提示仍为 v13。
`protocol["phased_features"]` 新增四个默认开启的开关，可分别关闭做对照。

| 开关 | 复核重点 |
|---|---|
| `trace_reads` | 仅在公开行为测试取得部分进展时匹配 pytest 短栈与完整的单项 JUnit 失败。未读源码须可读可改，显式行区间包含栈帧，单侧至多 40 行，总计至多 61 行。与已读源码共用每轮一次的配额。 |
| `partial_guard` | 同一目标、超时和完整用例集合下，若相同剩余项改抛另一类异常，且共同调用点下出现改动文件的新帧，保护较早的已测部分候选。两项开关均开启且剩余资源够用时才沿新帧发起第二轮。记录被拒补丁，完整通过后导出当前版本。 |
| `read_budget` | 只对普通定位阶段成功查阅后的下一次决策缩短输出。菜单无编辑时上限 2,048，混合菜单上限 12,288，前一次输出达到 8,192 时混合上限为 8,192。均受配置上限约束。截断重试恢复配置上限，须重新通过预算检查。 |
| `compact_prompt` | 保留工具参数和编辑说明，缩短查阅说明。最近五条笔记保留发现，仅最新一条保留理由和下一步。原始轨迹不变。 |

工程回归见 `agent_core/tests/test_phased_v10.py` 和 `runtime/tests/test_candidates.py`。
离线复核时将历史请求、脚本续接和新模型请求分开统计。回放依次验证调用点补读、
改动后出现新异常、自动重定位及同目标复测，并用连续截断和再次失败检查最终导出。
本机记录在 `runs/v10-14/`。保留原目录，重放须另选批次目录。

## phased v9 真实开发集验证 · 2026-12-14

使用 `--policy llm --toolset repo-v2 --workflow phased` 显式启用，记录为 workflow 9、revision v9、提示 v17 和 finish v2。
默认 baseline 提示保留 v13。下文按版本保留开发记录，历史版本的提示、开关和测试设置只描述当时的实现。

每道 dev 题以 `deepseek-flash` 自主求解一次。沿用最多 40 步、30 个工具动作、1,200 秒、
480,000 token、单次输出 32,768 token、请求 120 秒、单次公开测试 60 秒和每题估算 US$0.50。
候选冻结后独立判分，需求和回归全部通过才确认解决。未执行留出 test 组。

| 任务 | 独立需求 | 独立回归 | 结果 |
| --- | ---: | ---: | --- |
| Sphinx 10673 | 1/1 | 9/9 | 恢复解决 |
| SymPy 20438 | — | — | 验收无效 |
| Pylint 7080 | 1/1 | 120/120 | 保留 |
| scikit-learn 25102 | 2/2 | 59/59 | 保留 |
| Requests 2931 | 1/1 | 84/84 | 保留 |
| Django 12155 | 1/1 | 6/6 | 保留 |
| pytest 5631 | 1/1 | 15/15 | 保留 |
| Flask 5014 | 1/1 | 59/59 | 保留 |

确认解决 7/8。Sphinx 在首次编辑后仍有同一警告，控制器补读发出点，模型修改后同目标复测通过。
SymPy 的两个公开行为仅通过一个，修正后剩余异常改变，独立判分器无法给出有效结果。
pytest 公开目标有跳过，独立验收全部通过。每题一次运行，不能将变化单独归因于某个开关。

121 次请求均有用量记录，输入 557,036、输出 212,752，合计 769,788 token。
按每百万输入和输出分别 US$0.30、US$1.20 逐请求估算，共 US$0.422411。
v8-C 的 4 次请求没有返回用量，取两版均完整记录的 SymPy、Django、pytest、Flask 配对，
总 token 从 388,431 降至 314,703，估算费用从 US$0.180773 降至 US$0.162446。
费用以服务商账单为准。原始请求、数据包、工作区副本和判分材料保留在本地。

## phased v9 离线复核

v8-C 的 Sphinx 在编辑后仍出现相同警告，修正时改动了全局日志处理，警告消失但
返回码仍失败。检查同目标、同用例和同断言下的发出点重读、拦截与候选选择。
SymPy 通过一项后，剩余异常的对象发生变化，修正时连续收到空白正文。
用冻结响应复现该分支，区分空白、截断和普通解析失败，核对恢复只执行一次。
保留原实验预算和真实历史结果，用同一批请求比较输入体积，独立记录脚本续接。

v9 的四个新增开关位于 `protocol["phased_features"]`，默认开启。

| 开关 | 复核重点 |
|---|---|
| `warning_guard` | 公开基线警告在改后重现时，优先使用首轮补读额度查看此前未修改的发出点。拦截修正阶段的全局启动钩子和显式过滤。相同退出码断言丢失警告时保留原诊断，选回最近仍能复现警告的实测候选。 |
| `partial_repair` | 只对确认执行的公开行为目标比较完整失败集合。原失败项严格减少且剩余项没有出现新异常类型时给出部分修复提示。仍须复测完整目标和原有回归。 |
| `blank_recovery` | 首次空白使用已有解析纠错，连续两次空白后与连接中断、超时共用一次恢复决策。无额外解析轮次，不重复派发工具。 |
| `compact_evidence` | 紧凑表示已完整显示的编号源码、匹配和工具结果，保留行内空格、截断提示和修改失效规则。原始轨迹保留完整内容。 |

离线配对时逐次核对相同的读区间与行号，仅替换近期历史，分开报告序列化字节数和
适配器估算。冻结回复携带的历史 token 用量只用于预算模拟。真实模型的输入、输出、
费用和自主修复率必须重新实测。所有脚本续接都须在回放来源表中标出。

## phased v8-C 离线复核

v8 实跑中，Pylint 的候选使递归检查出现初始化异常，随后连接中断。SymPy 的宽测试
通过后，题面行为仍有缺口。scikit-learn 在超时恢复时触及输出上限。复核时先用
同一公开复现比较编辑前后，再检查已有公开回归目标。保留失败候选和选取原因，
检查缺失、跳过、不同目标及后续有效修改不会被误判为退步。用假传输覆盖连接中断、
长响应、鉴权错误、费用与时间边界，核对未知用量只预留一次。回放禁用真实请求和
独立判分，脚本提供的修正不能计作模型解题成绩。

通过 `protocol["phased_features"]` 可以逐项关闭以下默认开启的功能。

| 开关 | 核对项 |
|---|---|
| `behavior_probe` | 只对 dev 中匹配到已审核样例的公开题面和已有 Pylint 复现增加改前检查。修正后同目标复测，通过再执行已有公开回归。 |
| `candidate_guard` | 对配置了改前单一目标的任务保存可比补丁。按用例比较通过、断言失败、异常，仅当无用例改善且至少一项退步才选回较好版本。 |
| `connection_recovery` | 临时连接中断转为下一次决策，与超时共用一次机会。关闭后沿用旧的短读或重置重试。 |
| `adaptive_recovery` | 恢复发送前从原单次上限逐次减半试算，最低为原上限与 8,192 中的较小值。关闭后固定使用该较小值。 |

公开样例只从受信任的本地测试模板安装。题面仅选择模板，不执行题面代码。
控制器的 `verification.behavior.fixed` 仅描述同组公开行为由红转绿。
还须分别检查 `regression`、`verification.status` 和独立验收。预算不足、跳过及收集异常均不能报告完整通过。
保留 `controller/candidates/tested-*.patch`，发生回选时还保留 `rejected.patch`。
这时工作区仍是最后编辑状态，最终判分和补丁比较应使用 `final.patch`，并核对
`submission.json` 中的候选哈希。运行摘要中的 `request_failures` 记录恢复结果，
`timeouts` 仅保留超时事件。

## phased v8-A / v8-B 复核

v7 在两次编辑前请求超时后均直接冻结了空候选。先区分请求超时、工具超时和
整题时间耗尽。用假传输覆盖首次请求与格式纠错请求超时，在下一次决策前扣除
未知用量预留，核对日志、调用次数和实际派发，验证恢复请求也失败时不会重复执行工具。
对已有修改，只有存在可信公开目标且有执行余额时才自动验证。

长诊断压缩要保护题面中的配置、命令、期望行为、不同路径及错误类别。去重只使用
实际展示且仍有效的行，截断、编辑和离开上下文窗口的情况都要单测。冻结回放只使用
公开输入与历史动作，脚本提供的恢复结果须单独标明。

显式启用 `--workflow phased` 时工作流版本为 8。默认阶段提示为 v15。
在任务协议的 `phased_features` 中可分别关闭下列四项，原有 v7 开关继续保留。
关闭全部新开关仅用于当前版本内的对照。历史成绩沿用冻结版本与原运行记录。

| 开关 | 默认行为 | 复核证据 |
|---|---|---|
| `timeout_recovery` | 每题一次，计入下一决策，只发一个请求。沿用原单次截止时间与整题预算，恢复输出取配置值和 8,192 的较小者，最近历史至多两条。 | `workflow.timeouts`、`model_attempts` 中的 `timeout_recovery`、`unknown_reserved_tokens` |
| `compact_context` | 仅在长日志代码块中按路径及诊断码归并重复记录，保留首尾和省略数。动作的 `note.full_task=true` 可请求下一次完整题面。 | `workflow.decisions` 中的 `original_task_chars` 和 `task_chars` |
| `read_ranges` | 仅复用最近窗口内实际展示的完整行。已改文件失效，完全重叠不派发工具，多段缺口先读第一段并提示其余范围。 | `read_resolution`、`requested_args`、`missing_ranges` 及轨迹的 `remaining_ranges` |
| `direct_verify` | 有效编辑后，模型显式要求验证且实例仅有一个可用的优先公开节点时，同步切换到该节点。编辑检查仍优先。 | 同一决策记录模型请求与控制器选择的目标，轨迹 `action_source=controller` 且保留该次模型用量 |

超时只认适配器请求的截止事件。先为未返回的用量保留额度，再核对阶段剩余动作、
决策、时间、token 和费用。恢复请求本身按消息 UTF-8 字节数加输出上限保守检查，
不允许嵌套重试。存在未验证修改时，可复用优先公开目标或已确认执行的改前目标。
没有可验证目标时保留候选并停止。已知费用、未知预留和服务商账单需分别解释。

运行 `python -B -m unittest agent_core.tests.test_phased_v8` 做专项检查。七组工程
测试仍使用下方的 unittest 命令和 `experiments/repo_split/tests`。本地回放和核验材料
在 `runs/v8-13/`，不加入版本库。脚本续接不计自主成功，跳过的公开测试保持部分验证状态。

## phased v7 复核

先对照公开目标、修订、时限、用例集合及完整诊断。Sphinx 可能先发生编辑引入的
异常，消除异常后才再次出现原始警告。仅放宽失败签名还会丢失改过的发出点。
已过期位置只用于选择一个补读窗口，不能把旧文本当成当前代码。Django 在第三次
编辑后可能直接进入验证，新增缺失名称应在编辑观察中返回。环境校准与策略改动分列。
离线用合成回归和冻结 dev 动作验证，遇到分叉点先保存证据，脚本提供的动作单独标注。

- `--workflow phased` 为 v7。任务协议中的 `baseline_probe` 仅对已配置的单个优先公开节点生效。
  `phased_features` 的 `restored_failure`、`refresh_locations`、`static_review`、`phase_tools`、
  `related_sources` 分别控制基线恢复路径、过期位置补读、定向编辑修正、工具提示和调用关系提示。
  这些开关用于拆分机制，关闭它们不等于获得历史 v6 的运行环境。
- `workflow.verification.tests` 区分跳过、无测试、缺失目标、执行异常和失败。只认有效独立验收；
  即使需求和回归全部通过，也要单独记录公开构建中的残留警告。检查 `rounds` 中的
  `candidates`、`locations`、`refreshed` 和 `reason`，不得把过期线索算成当前命中。
- `workflow.review` 记录编辑检查、一次定向修正及余额不足时的跳过。使用原编辑快照执行的分析
  已包含在编辑动作和时间内。额外编辑、自动预检、补读、复测按原预算计数。
- Django 和 scikit-learn 的公开运行环境校准在任务协议中单列为 `calibrate_public_runtime`。
  原生扩展必须与配方一致。本机历史 1.3.0 包只保留作对照，校准时用 `--data-dir runs/esp05`
  选择 1.2.2 包。重验冻结候选与重新求解分开记录。预检过程不向模型发送任何材料。
- 本地离线验收入口和证据留在 `runs/v7-13/`，不加入版本库。合成单测不依赖本机数据包。

## phased v6 离线复核（hxy）

整文件失败数相同不代表诊断相同。优先使用实例声明的公开节点，对比实际目标、
时限、用例名与去除临时位置后的诊断。重复警告应先回看已读发出点，不要只看上次编辑处。
参数错误须在派发前纠正，分别统计决策、传输尝试、实际动作和有效补读。

- 先设 `$env:PYTHONUTF8='1'`、`$env:PYTHONIOENCODING='utf-8'` 和 `$env:GIT_CONFIG_COUNT=0`。
  用现有虚拟环境的 `python -B -m unittest discover -s <目录>`，包含下列六组和
  `experiments/repo_split/tests`。网络相关单测只使用假传输和本机回环服务。
- Sphinx 的 JUnit 消息含两条警告及 pytest 的进程对象展开。初版回放因截断保守地
  没有触发第二轮。可见测试工具 v4 在警告消息里先剥离附加的 `+ where` 展开，再限长。
  失败条数与摘录不符、摘录截断、跳过、无收集、执行异常或实际参数不明时，不启动第二轮。
  不要通过统一成 `AssertionError`、忽略文档名或改断言来获得匹配。
- 工具检查 `workflow.verification.rounds` 与 `workflow.decisions`，传输检查
  `model_attempts` 和 `unknown_reserved_tokens`。因阶段预留没有发请求的步骤也计入
  `decision_steps`，不能用轨迹行数或 HTTP 尝试数代替。预留不是账单。
- 本地 `runs/v6-13/acceptance.json` 和 `runs/v6-13/复盘.md` 记录 2026-12-13 结果。
  Requests 窄节点只检查回归；Sphinx 的额外公开 fixture 仍来自本机经校验的历史材料，
  在回放副本创建时安装并排除出候选，不会随普通检出自动获得。两题均经过独立验收；
  自动定位和脚本编辑必须分开报告。工程测试只用合成夹具，不依赖上述本地记录。

## 核心五组 + 门户套件

```powershell
python -B -m unittest discover -s agent_core/tests   # 核心
python -B -m unittest discover -s tools/tests        # 目录 / 工具子集守门
python -B -m unittest discover -s runtime/tests
python -B -m unittest discover -s mvp/tests
python -B -m unittest discover -s experiments/sphinx_7462/tests
python -B -m unittest discover -s web/tests          # 调试门户（registry / CLI / server）
```

前五组是 AGENTS.md 规定的核心套件，标准库即可运行。`web/tests` 覆盖 Web
门户（`tasks/registry.py`、`scripts/run_task.py`、`web/server.py`）；其中
server 测试需要 `fastapi`/`httpx2`（已列入 `requirements-web.txt`），门户以外的代码
仍保持零依赖。

## 已知本机失败

- 旧 `test_repo_backend.py` 的 2 个 git 2.37 失败随 `ToolRunner` 一起移除；
  若重新引入等价 patch 测试，仍应按 git 版本判定。
- 本机（Linux，`/usr/bin/python3` 未装 pytest）`runtime` 的
  `test_vertical_slice.test_read_patch_test_finish` 与 `experiments/sphinx_7462`
  的 4 个用例失败，是环境缺 pytest / py3.9 venv 所致，与门户改动无关；门户的
  preflight 会把这类环境问题显示成红灯，避免误判成“模型没修好”。

## 常见误判

| 现象 | 说明 |
| --- | --- |
| `python mvp/run_demo.py --max-steps 3` 失败 | 这是 demo 预算，预期 `budget_exhausted`；不是测试 |
| `test_mvp`/`test_demo` 在 CI Windows 报 `???` | cp1252，见 `ci-encoding.md` |
| CI Windows 测试路径 `RUNNER~1` 与 `runneradmin` 不相等 | `Path.resolve()` 会展开 8.3 短名；比较 `resolve()` 后的路径，不要比较原始字符串 |
| tempfile 清理 `PermissionError` | DSH 沙箱的 ACL；在完整权限/正常临时目录跑 |

## 提交前

至少跑受影响的套件；改到 runner/toy 时跑 `mvp` + `agent_core`，改到
visibility/handler 时跑 `runtime` + `tools`。

## Phased v4 的离线验证与开发题对照

CLI 使用 `--policy llm --toolset repo-v2 --workflow phased` 开启阶段控制。
可先用 `--preflight` 核对运行环境。

```powershell
python -B -m scripts.run_task --task dev-requests-2931 --policy llm --toolset repo-v2 --workflow phased --preflight
python -B -m unittest discover -s agent_core/tests -p test_phased_workflow.py
python -B -m unittest discover -s runtime/tests -p test_workflow_session.py
```

定位达到 12 次动作或 10 万 token 边界后收紧。控制器预留 6 次动作和 6 个决策步，
token 预留底线为 6 万。看到有效的可见失败后，模型可作有限补读和源码修正。控制器以
原测试节点和有效超时复测，轨迹中的 `action_source` 可核对是模型还是控制器派发的动作。
Pylint 7080 的可见测试在一次性源码副本中执行，测试缓存只生成在该副本或临时目录。

开发题对照固定 DeepSeek Flash、repo-v2、单次初始输出上限 32,768 token、每题总上限
480,000 token 和费用上限 0.50 美元。每题最多 40 个决策步、30 次工作区动作和 20 分钟，
单次可见测试最多 60 秒。Requests 2931、Sphinx 10673、pytest 5631 和 Flask 5014 每题每组
各跑一次。独立验收使用冻结评测用例和每题的校准环境。Sphinx 三组都获得同一条由公开题面
构造的复现作为实验输入。发布的 CLI 可运行各任务原有的公开测试。

| 指标 | 远端旧版 `1dcaa16` | Phased v4 |
| --- | ---: | ---: |
| 独立验收完整通过 | 3/4 | 4/4 |
| 需求通过 | 3/4 | 4/4 |
| 回归通过 | 167/167 | 167/167 |
| 模型 token | 914,189 | 436,251 |

Requests v4 的精确公开节点先失败，模型修改源码后，控制器以同一节点和 60 秒时限复测通过。
