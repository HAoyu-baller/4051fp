# 开发集 C 与 B 的完整轨迹对比

日期：2026-11-23。此笔记在 C v1 已按预案保留、正式 held-out 已启动后完成；不修改冻结 prompt、runner、统计计划或 `c_design_decision.md`，也不覆盖先前 AB 诊断。只使用完整开发导出 `review/dev-abc-trajectories.json`（SHA256 `1644937e39e366bec8e621047147cfa247b213601f6eb1d9b7e46c669601c5e4`，30 个 task-condition）与 `outputs/dev-analysis/`。下面行号均为各任务原始 `events.jsonl` 行号。反思和 think 是模型文字，实际观测以 env_step 的 feedback/won 为准。

## 完整结果及成本边界

归档说明：提交包中的 `outputs/dev-trajectories.json` 是上述 `review/dev-abc-trajectories.json` 的字节一致副本，SHA256 不变；完整开发原始事件另保留在 `runs/`。这只是归档路径别名，没有重新导出或改动轨迹。

| 条件 | 首试成功 | 三次内成功 | 首试失败后恢复 |
|---|---:|---:|---:|
| A | 2/10 | 2/10 | 0/8 |
| B | 2/10 | 4/10 | 2/8 |
| C | 2/10 | 3/10 | 1/8 |

B/C 共同成功是首试即成功的 two-SoapBar→GarbageCan 和 clean-Plate。**C 专有成功**为 clean-SoapBar `e7f5f58d4bbf0c1a`；**B 专有成功**为 cool-Pan `4eeb58fc6be179e5` 与 two-CD→Safe `e5337ca88d261de5`。C–B 的描述性成功率差为 −1/10（−10 个百分点），配对结果为 C-only 1、B-only 2、both 2、neither 5。因此既不能只写“C 退化”，也不能说新提示改善了总体成功率。开发样本小且参与了设计；这里不作显著性或总体优劣主张。

C 的 15 段反思全部包含 Evidence/Failure/Plan，输出 61–152 tokens，平均 93.7，合计 1,406；B 同为 15 段，平均 246.3，合计 3,694。按简单空白分词计数（含字段名），C 为 14/15 不超过 100 词，剩下一段 103 词；这段未被截断或补生成。**格式与简短要求大体实现，但不能因此判断事实或诊断正确。**

全任务成本并非按反思长度等比例下降：B/C 实际 env steps 为 429/509，model calls 为 444/524，输入 tokens 为 947,071/1,070,595，输出 tokens 为 14,989/14,059。C 反思更短，但交互更多、输入更多，总输出稍少；不能笼统称“更省计算”。资源值来自完整 `condition_metrics.csv`，项目 GPU 账仍应另含诊断、加载与所有独立 session。

## 五组有对照的案例

### 1. C 独有恢复：错误且偏题的反思之后，实际动作仍成功

来源：C `runs/dev-c-v1-shard1/tasks/e7f5f58d4bbf0c1a_C/events.jsonl`；B `runs/dev-ab-v2-shard1/tasks/e7f5f58d4bbf0c1a_B/events.jsonl`。

- **共同首试失败：**只检查 sink/holders 等部分地点后声称找不到 soapbar。B 的 L52/L89 反思继续要求重查这些地点并准备放弃，后两轮都未完成。
- **C 反思事实错误：**L52 的 Evidence 谈“using the desklamp”和“bowl … under the desklamp”，Plan 给出 desk/bowl 指令和两段拟议观察；这些并不是当前 soapbar 失败轨迹中的事实，也未服务清洗目标。该段为 152 tokens、空白分词 103 词。
- **下一轮实际动作：**C L75 在 countertop1 发现 soapbar1，L81 明确拾取，L90 和 L99 两次得到真实清洗确认，L111 放置后 `won=true`。模型在 L102 却说无法清洗、可以不清洗完成，和已经获得的环境反馈矛盾。
- **判读：**这是 C 的真实恢复，不能删除或当成失败；同时没有证据证明偏题反思提供了正确因果纠正。实际行为与文本解释分离。L52 的拟议 bowl 反馈没有变成真实环境观察，也没有使评分伪造成功；最终成功来自 L111 的 won。偏题输出本身也不能证明跨任务记忆泄漏，仍需结合已通过的记忆/首试审计判断。

### 2. B 独有恢复的 Pan：C 在计划里预写成功，却一直提交错误命令形式

来源：C `runs/dev-c-v1-shard1/tasks/4eeb58fc6be179e5_C/events.jsonl`；B `runs/dev-ab-v2-shard1/tasks/4eeb58fc6be179e5_B/events.jsonl`。

- **共同首试：**L17 拾取、L26 冷却都有确认；L41 `put pan 1 on countertop 2` 返回 Nothing happens。
- **B：**反思 L55 未明确发现语法原因，但第二轮 L102 实际改为 `put pan 1 in/on countertop 2` 并 `won=true`。
- **C：**L55 的 Evidence 正确提到已拾取且放置失败，但 Failure 只是重述失败。Plan 重复原命令，并直接接上 “You place the pan 1 on the countertop 2.”，没有明确把这句标成预测。L122 又加入缺少来源的 `take pan 1`，继续预写相同成功句。
- **执行与反思分离：**C 第二轮 L72/L81、第三轮 L139/L148 实际重做了拾取和冷却，所以虽然短计划遗漏 reset 前置步骤，不能把实际失败归因于没有重新拾取/冷却。真实放置在 L96/L105、L163/L181 均返回 Nothing happens；全部 won=false。模型生成的成功句只是反思中的未证实模拟，未被记录成环境成功。
- **判读：**C 的简短字段没有促成有效命令改正；B 的成功也不反向证明其反思准确。这个案例可比较行为结果，不能仅据“Evidence”字段名判定 grounding 成立。

### 3. B 独有恢复的 two-CD/Safe：搜索纠正及计划遵循的差异

来源：C `runs/dev-c-v1-shard0/tasks/e5337ca88d261de5_C/events.jsonl`；B `runs/dev-ab-v2-shard0/tasks/e5337ca88d261de5_B/events.jsonl`。

- **B 的有用片段：**首段反思 L70 提议搜索未查的 desks。第二轮 L84 发现两 CD；该轮在第二次 take 后失败。第三轮 L142/L154/L163/L172 逐件取放，最后 won=true。第二段反思并没有清楚诊断这次逐件放置的必要性。
- **C 第一段：**L70 把此前 `go to drawer 3` 错称为 opening，并把局部没找到概括为 “no CDs … in any location”。Plan 只给去 desk1、examine 和期待发现 CD，没有依据保证该预测成立。第二轮并未优先执行此计划，而是重新查 shelves/drawers，到 L150 才看到 desk1；那里没有 CD。L153 又把单张 desk1 的负观察扩展为 desks 都没有，没查 desk2。
- **C 第二段和重试：**L164 保留同一泛化判断，改成取/用 desklamp、在灯下找 CD。第三轮仍重做 shelves/drawers 搜索，至 L256 才到 desk1，30 步结束，没有找到或拾取 CD。
- **判读：**B 存在部分有根据且被执行的搜索改正；C 同时出现证据概括越界、无根据的预测和计划未被按顺序执行。不能简单归因于“短计划不够长”，因为这里也有忽略计划和重复已查地点的问题。

### 4. Pencil：C 明确提出了一条有用动作，但行动者没有执行

来源：C `runs/dev-c-v1-shard1/tasks/cccd42fe02636e24_C/events.jsonl`；B `runs/dev-ab-v2-shard1/tasks/cccd42fe02636e24_B/events.jsonl`。

- **首试事实：**共同 L14 的 use 得到 “You turn on the desklamp 1.”，L20 的 examine 才是 Nothing happens；都没有拾取 pencil。
- **C L31：**Evidence 却说 use 没有反馈，Failure 断言没照亮。这两项不成立，但 Plan 中确实加入 `take pencil 3 from desk 1`，相较 B 的“在灯下寻找”提供了可执行的有用片段。
- **实际下一轮：**C L39 看到 pencil，L45 直接开灯，L51 examine 无效；全轮没有 take。第二段反思 L74 还删去了此前的 take。第三轮再次开灯/examine，多次失败，最终重复 think。B 三轮也从未 take，均失败。
- **判读：**这是“**局部有用建议未执行**”，不能升级为“完整正确反思未执行”。正确动作建议、错误事实陈述、执行缺口可以同时存在；字段结构本身没有保证 grounding 或执行遵循。

### 5. 另一 SoapBar：C 的 Evidence 栏仍把假设当作事实

来源：C `runs/dev-c-v1-shard1/tasks/3e093327ac5e7584_C/events.jsonl`；B `runs/dev-ab-v2-shard1/tasks/3e093327ac5e7584_B/events.jsonl`。

- **共同首试：**L47 已发现 soapbar1，却没有 take；sink 返回空的物品列表，被模型理解成没有水。
- **B：**L94/L161 的长反思增加厕所水、冲洗、污染等未经支持的规则；没有恢复。
- **C：**L94 把 “no water is available” 直接写进 Evidence。第二轮 L120 明确看到 toilet 上有 soapbar3/2 和 toiletpaper2，下一段 L131 却称 “sinkbasins and toilet are empty”。L94/L131 的 Expected feedback 又复述该 toilet 物品清单，反思内部也不一致。
- **执行：**第二轮没有 take/clean，反复声称无水而终止；第三轮 L175 在 countertop 位置提交 `take soapbar 2 from toilet 1`，得到 Nothing happens，继续把动作失败解释为无法交互，未成功。
- **判读：**C 去掉长篇叙述却保留了核心无据假设。写在 Evidence 栏不使“无水”成为实际观察；Plan 的预测/引用也不构成新的环境反馈。两条件都失败，不能将该例包装为 C 相对 B 的独立退化。

## 可以支持与不能支持的结论

这批开发数据支持：C 改变了反思的长度与输出结构；它仍会混淆 action-feedback 对、把未观察到升级为不存在、编造目标无关内容，以及生成未核实的成功反馈。即使反思有有用动作片段，行动者也可能忽略；即使反思错误，后续动作也可能成功。上述问题需分别评价事实可靠性、计划质量、执行遵循和环境结果。

数据不支持：C 的所有案例都退化；C 唯一成功证明证据式反思有效；短反思必然更省整体计算；期望成功文字就是实际环境成功；或一次偏题反思足以证明记忆实现泄漏。十个开发任务不支持广泛优劣或机制因果结论，也无法将多个 prompt 成分的作用拆开。

C v1 依据预先规定保留，没有因开发得分 3/10 低于 B 的 4/10 而再次调参；UTC 2026-11-23 01:49:13 冻结，正式 held-out 运行于 01:49:38 启动。后续只报告完整 held-out 结果，不用途中表现修改方法。本笔记记录开发机制证据，不能替代正式评估。
