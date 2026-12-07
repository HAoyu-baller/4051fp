# 三分钟记录回放演示

本演示是 **RECORDED REPLAY，不是实时 agent**。页面只读取 `export_trajectories.py` 从实际事件日志导出的记录，不调用模型或环境，不解析 prompt 中的 few-shot 示例。它展示所有导出的任务—条件组合，失败结果同样可选。成功教程 `logs/training_tutorial_legacy.json` 是另一份人工训练任务记录，不能冒充模型结果。

## 生成与打开

在项目根目录执行。正式评估和审计完成后，导出两个互不重叠的正式 shard；以下命令不能用开发记录替代正式输入：

```bash
python scripts/export_trajectories.py \
  --runs runs/eval-final-shard0 runs/eval-final-shard1 \
  --output outputs/eval-final-trajectories.json
python scripts/build_demo.py \
  --input outputs/eval-final-trajectories.json --output demo/replay.html \
  --expect-split eval --expect-tasks 30 --expect-conditions A B C
```

完整网格检查要求 30 × 3 = 90 个唯一组合。缺失/重复会报错，不能把缺失任务当作失败补齐。默认拒绝覆盖已有页面；明确要重建时使用 `--overwrite`，同时保留旧导出及来源说明。

双击 `demo/replay.html` 即可离线打开。它是一个独立文件，没有 CDN、外部字体、网络 API 或服务器依赖。白底、黑字和蓝色按钮用于投屏；浏览器正常缩放即可。**Task → Condition → Attempt** 选择记录，**Prev / Next** 按记录的顺序推进；**Next attempt** 跳到下一次真实尝试。反思和下一次 memory 也在时间线中；下方折叠面板可并排核查当前 memory、反思原文和下一次实际输入 memory。

下拉框编号是页面的任务显示顺序，不是统计图的冻结清单序号。演示案例请按完整 task ID 或任务名和 trial ID 匹配，例如下拉框中的 Potato 任务与案例 E01 的清单第 4 题是同一条记录。

开发验证使用：

```bash
python scripts/build_demo.py \
  --input outputs/dev-ab-v2-trajectories.json --output reproduced/demo-dev-ab-v2.html \
  --expect-split dev --expect-tasks 10 --expect-conditions A B
```

开发页面明确标记 DEVELOPMENT PREVIEW；没有 C 时，C 选项显示不存在并禁用。它不用于提出正式效果结论。

## 可选环境教程：四条预先指定的命令

讲 agent 之前，可用约 30 秒展示训练任务 `pick_and_place_simple-AlarmClock-None-Desk-307`。目标是把闹钟放到书桌。以下来自 `logs/training_tutorial_legacy.json`，是固定脚本的 CPU 接口验证，模型调用为 0，**不属于 agent 测试成绩**：

| 命令 | 真实反馈要点 | won |
| --- | --- | --- |
| `go to sidetable 1` | 到达后看到 alarmclock 1 等物品 | false |
| `take alarmclock 1 from sidetable 1` | 确认拾取 alarmclock 1 | false |
| `go to desk 1` | 到达 desk 1，返回该处物品列表 | false |
| `put alarmclock 1 in/on desk 1` | 确认放置，reward=1，done=true | true |

由此说明：观察到物品不等于持有物品；成功由环境 `won` 决定。教程命令是在查看这一个训练任务后预先指定的，不能把相同权限或答案提供给正式评估 agent。原 JSON 保留完整初始观察、反馈和游戏文件 SHA。

## 三分钟讲解提纲

| 时间 | 操作 | 应说清的事实 |
| --- | --- | --- |
| 0:00–0:25 | 指向 RECORDED REPLAY、split 和数据条目数 | 这是保存的真实交互回放；模型固定，研究变量是反思指令；本页面不是性能统计报告。 |
| 0:25–1:00 | 选同一任务，查看 A/B/C 的第一次尝试和 source | 任务、起点和首试设置受控；`won` 来自环境，不采纳模型自称成功。指出具体 event 行号与文件 SHA。 |
| 1:00–2:10 | 展示一个初次失败 → 反思 → 下一 attempt memory → 后续动作的连续链 | 区分反思说了什么、下一次实际上做了什么，以及整任务是否成功。重置清空物理状态，文字记忆保留；不要把“反思合理”直接等同于“有效”。 |
| 2:10–2:40 | 切换同一任务的另一条件，或一个相反结果案例 | 如实展示无帮助、退化、只改变局部行为或成功的实际情况；没有某一类就明确说未观察到。 |
| 2:40–3:00 | 指向完整结果表和全部案例选择器 | 用完整 30 个配对任务的结果、成本和不确定性概括结论；说明一个模型、一个配置和小样本的局限。 |

以下两个案例在完整评估结束后为演示目的选取，用来展示相反结果，不能估计机制发生频率。页面保留全部 90 个组合，包括 59 个最终失败的任务—条件记录。所有行号指向相应 `events.jsonl`；短哈希用于定位任务目录，完整 task ID 见表后。

| 角色 | task_id / condition / attempts | event 行号 | 选择理由 |
| --- | --- | --- | --- |
| 主链条：C-only 恢复 | Potato → GarbageCan，`08d7ae019792e1ce_C`，attempt 1→2 | 首轮 L56；反思 L70；下一轮 memory L72；拾取 L102、加热 L111、放置 L123 | `put … in …` 失败后，C 承认原因未明、提出 `in/on`；下一轮实际重做拾取/加热并使用该形式，L123 won=true。计划未列全 reset 前置步骤，不能称整段反思完美。 |
| 相反结果：B-only 恢复 | two-Pillow → Sofa，`a5a0763eceb56a21_B`，attempt 1→2；对照同任务 C | 首轮见两枕 L20、放一枕 L35；B 反思 L94；下一轮 memory L96；取第二枕 L132、放置 L141 | B 建议重查 armchair 并实际执行，两枕逐件放置后 won=true。C 反思 L94 错把 cabinet 行为概括成不能打开，下一轮绕开已有枕头位置继续搜寻，三轮均失败。 |

主链完整 task ID：`json_2.1.1/valid_unseen/pick_heat_then_place_in_recep-Potato-None-GarbageCan-10/trial_T20190907_161853_945788/game.tw-pddl`。原日志为 `runs/eval-final-shard1/tasks/08d7ae019792e1ce_C/events.jsonl`，SHA256 `202e099121316a11d3449da29bf61ee4710542f525afa1a0eb0bf6b6ba804ee1`。同任务 B 在下一轮 L123 执行无依据的 `break potato 1 into smaller pieces`，得到 Nothing happens，最终未成功。

相反结果完整 task ID：`json_2.1.1/valid_unseen/pick_two_obj_and_place-Pillow-None-Sofa-219/trial_T20190907_163327_486300/game.tw-pddl`。B 原日志为 `runs/eval-final-shard1/tasks/a5a0763eceb56a21_B/events.jsonl`，SHA256 `0a5d7d6d057b8aaca9c47d60b649d246e28e3da2c3e72a17e489a9b8a3b22ebb`；C 对照的 SHA256 为 `cb77c3b9eeb4c2cdfcff45291f31999b386f9009dc6100559697a5e25d4935c8`。C 首轮 L62/L77 其实确认柜子打开，L68/L83 失败的是 `go to`，所以“cabinet 不能打开”并非可靠事实。

建议口述：先展示 Potato C 的初次失败、反思帧、下一轮 memory，再到 L123 的环境成功；指出下一轮重新拾取和加热并未被跳过。随后切换 Pillow B 的 1→2 轮及 C 的失败反思，说明局部成功案例不能证明 C 普遍更好。结尾引用完整结果：三次内成功 A 5/30、B 12/30、C 14/30；C−B 为 +6.7 个百分点，配对 95% 区间 −13.3 到 +26.7，尚不能确认稳定优势。

## 证据与安全边界

动作、raw feedback、模型实际收到的 observation、反思和 memory 均原样展示；UI 标签不属于模型内容。模型字符串只经 `textContent` 写入页面，嵌入 JSON 对 `<` 等字符转义，内容安全策略禁止网络连接和额外脚本。不要手工编辑页面中的数据来修饰轨迹。

每帧显示 run、task、condition、attempt、源日志路径、行号、event-file SHA256；页尾显示导出文件及 builder SHA256。SHA 是导出时的身份记录，页面不自动验证磁盘上的原日志；答辩前须使用保留的源文件核验。导出只呈现产生已完成 attempt 的执行段；中断片段仍在原始日志中，其成本仍需纳入资源统计。
