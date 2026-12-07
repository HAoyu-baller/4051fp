# Project 3 中文说明

本项目已完成实验，研究固定语言模型在 text ALFWorld 中失败后，反思能否改善重试，以及修改反思指令是否优于原版 Reflexion。使用 Qwen2.5-7B-Instruct，未训练或微调。

## 方法与贡献范围

复用 Reflexion 的动作提示、示例、反思示例、历史格式和文本记忆机制；工作是复现、受控比较及配套实验工程，不主张发明 Reflexion。

- **A**：重试，不保留反思。
- **B**：原版 Reflexion 反思指令与记忆。
- **C**：仅修改反思指令，要求 Evidence / Failure / Plan；示例与记忆机制不变。

固定 10 道开发题、30 道留出评估题。三组共享模型、任务、动作提示、贪心解码和预算；每题最多 3 次尝试，每次 30 次环境调用（含 `think:`）。重试前重置环境，B/C 只保留文本反思，不跨题共享记忆；成功以环境 `won` 为准。方法在正式评估前冻结。

配套实现包括 `run_experiment.py` 的本地推理、重试与日志，`analyze_comparison.py` 的配对统计，`audit_run.py` / `audit_suite.py` 的协议审计，以及 `build_demo.py` 的真实轨迹回放。Codex 辅助代码、分析和文档；定性案例复核不是人类盲评。

## 完整结果

| 条件 | 首次成功 | 三次内成功 | 初始失败后恢复 |
|---|---:|---:|---:|
| A | 5/30 | 5/30（16.7%） | 0/25 |
| B | 5/30 | 12/30（40.0%） | 7/25 |
| C | 5/30 | 14/30（46.7%） | 9/25 |

90 条任务—条件记录全部完成并通过审计。C−B 为 **+6.7 个百分点**，配对 bootstrap 95% CI **[−13.3, +26.7]**，精确 McNemar **p=0.727**；不能确认 C 优于 B。反思相对本项目的贪心无记忆对照改善恢复，结论不覆盖所有重试策略。

案例中，C 的土豆任务纠正放置语法后成功；鸡蛋任务虽成功，反思中的“需要盘子”解释仍错误；B 的枕头任务利用已观察地点恢复。8 对连续尝试覆盖 7 题，为事后目的性选例，不代表机制发生频率。

全部 10 次运行共 **2.435 RTX 5090 卡时**，含诊断与开发；正式评估占 **1.541 卡时**。两卡运行独立任务分片。诊断运行不计入正式准确率，但计入资源消耗。

## 文件导航

| 路径 | 内容 |
|---|---|
| [scripts](../scripts/) · [tests](../tests/) | 执行、统计、审计、回放与验证 |
| [manifests](../manifests/) · [prompts](../prompts/) | 冻结任务、配置、来源和 C 指令 |
| [vendor/reflexion](../vendor/reflexion/) | 上游实现及原许可证 |
| [outputs/eval-analysis](../outputs/eval-analysis/) | 全部正式统计与逐题结果 |
| [outputs/eval-figures](../outputs/eval-figures/) · [outputs/summary](../outputs/summary/) | 数据图、源表和资源统计 |
| [notes/eval_case_analysis.md](../notes/eval_case_analysis.md) | 案例证据与解释边界 |
| [demo/replay.html](../demo/replay.html) | 离线真实日志回放 |
| [artifacts/runs.tar.gz](../artifacts/runs.tar.gz) | 全部 10 次运行原始记录 |

在仓库根目录执行 `tar -xzf artifacts/runs.tar.gz` 可恢复 `runs/`；重算已有日志的统计无需 GPU。
