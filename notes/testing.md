# 测试与已知失败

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
