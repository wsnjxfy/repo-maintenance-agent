# phased v27 在 dev 开发集上的真实实验

2026-12-19 · DeepSeek Flash · phased v27 · 提示 v35 · extended-repair

**独立验收通过 8/8。** 首批运行 SymPy、Requests、Pylint，第二批补跑其余五题。Sphinx 首次因 HTTP 402 中断，首轮合计 7/8。充值后仅重跑 Sphinx，沿用同一冻结版本、模型和预算。下表统计最终八次有效求解，保留首次中断记录供核查。开发集参与了迭代，结果不能直接推断留出集表现。

| dev 任务 | 公开验证 | 独立需求 | 独立回归 | 工具动作 | 已知 token | 估算美元 |
|---|---|---:|---:|---:|---:|---:|
| dev-scikit-learn-25102 | passed | 2/2 | 59/59 | 34 | 457,919 | 0.261315 |
| dev-django-12155 | passed | 1/1 | 6/6 | 8 | 33,391 | 0.014375 |
| dev-sphinx-10673 | passed | 1/1 | 9/9 | 40 | 455,094 | 0.244113 |
| dev-pytest-5631 | invalid | 1/1 | 15/15 | 10 | 46,236 | 0.016982 |
| dev-flask-5014 | passed | 1/1 | 59/59 | 8 | 25,400 | 0.009130 |
| dev-sympy-20438 | passed | 2/2 | 93/93 | 46 | 453,656 | 0.267626 |
| dev-requests-2931 | passed | 1/1 | 84/84 | 26 | 83,674 | 0.038152 |
| dev-pylint-7080 | passed | 1/1 | 120/120 | 21 | 194,824 | 0.079448 |

## 验收与费用

- Pytest 公开验证无效，求解状态为 incomplete。独立验收有效且通过，按独立验收计分。Requests 和 Pylint 使用已校准的固定 Linux 虚拟环境独立验收，并核对候选补丁哈希。
- 每题最多 180 步、120 个动作、960,000 token、7,200 秒和 0.50 美元估算预算。请求时限 600 秒，公开测试时限 180 秒。显式选项为 `--workflow phased --phased-budget extended-repair`。
- 八题已知用量 1,750,194 token，估算 0.931141 美元。另有 57,998 token 未知用量预留。包含首次 Sphinx 中断时，九次尝试共计 2,279,702 已知 token，估算 1.244659 美元，另有 119,300 token 未知用量预留。估算按每百万输入和输出 token 分别 0.30 和 1.20 美元计算，实际费用以服务商账单为准。

[分题数据与中断记录](results.json) 中的 patch 为候选 SHA-256，unknown 为未知用量预留，variants 为公开变体通过数序列。[冻结配置](freeze.json) 列出仓库内冻结 Python 文件的 SHA-256。local_snapshot_sha256 对应本地快照包，包内另含本地运行脚本和归档前的笔记。
