# 正式评估的连续尝试案例分析

日期：2026-11-23。由Codex辅助做定性日志复核，仍待团队确认，不是人类盲评。来源是完整30任务×ABC的 `outputs/eval-final-trajectories.json`（SHA256 `d86d6384692ba6f68a14a491354b2c7fef23bbf24dea4f850033d49873f00649`），并逐一核对下列源JSONL SHA、真实event行以及反思逐字进入下一轮memory。

## 选择方式与分析单位

在完整结果和冻结审计已出之后，事后目的性选择8个 **failed attempt → reflection → immediately next attempt** 配对，覆盖7个不同任务；E05/E06是同一B任务的两个连续转换，不是两个独立样本。选择覆盖C独有恢复、B独有恢复、共同失败、局部建议未执行和错误解释后的成功，旨在展示不同现象，不用于估计某种机制发生频率或单独证明因果作用。没有声称穷尽所有反思，也没有把B/C两个条件本身当成连续attempt pair。

定量结论使用全部30个配对任务，而不是这8个案例。首试全为5/30；最终A5/30、B12/30、C14/30。C-only 5、B-only 3、两者成功9、两者失败13；C−B为+6.7个百分点，配对bootstrap95%区间[-13.3,+26.7]，exact/Holm p=0.7265625，不能确认C稳定优于B。

每个案例将环境反馈、反思内容、后续执行和环境won分开。`think:`和反思中的“预期反馈”都是模型文字，不能覆盖真实env_step。局部有用建议与错误解释可同时存在；成功也不能自动验证解释。CSV保留逐字反思、关键原始反馈、完整任务ID、行号、边界与文件SHA。

### E01 · 命令形式改正后恢复

固定清单第4题，C，attempt 1 → 2。来源 `runs/eval-final-shard1/tasks/08d7ae019792e1ce_C/events.jsonl`，SHA256 `202e099121316a11d3449da29bf61ee4710542f525afa1a0eb0bf6b6ba804ee1`。

- **失败事实：**首轮已拾取和加热土豆；L56的 put potato 1 in garbagecan 1 返回 Nothing happens。
- **反思核查：**L70准确保留放置失败，并承认原因未明；计划提出 put potato 1 in/on garbagecan 1，但省略reset后重新拾取/加热。
- **下一轮行为：**第二轮实际重新拾取(L102)、加热(L111)，再用in/on放置(L123)，won=true。
- **判断边界：**观察到计划中的命令形式被执行并伴随成功；不等于整段计划完整，也不单独证明这句反思的因果作用。

反思事件L70；前轮边界L2–L71，后轮边界L72–L124。前轮won=false；下一轮won=true。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E02 · 错误解释后仍恢复

固定清单第6题，C，attempt 1 → 2。来源 `runs/eval-final-shard1/tasks/df8c7d717a9e2e82_C/events.jsonl`，SHA256 `218d7a01688c61884308145b2ddc79556540ea89e9233bc4ca2bee8159458372`。

- **失败事实：**首轮清洗确认后，L71的 put egg 1 in microwave 1 返回 Nothing happens；countertop1的物品清单L23并没有盘子。
- **反思核查：**L94把失败解释为需要盘子，预写从countertop1拿plate1及把蛋放盘子的成功反馈；这是模型预测，非环境事实。
- **下一轮行为：**第二轮又清洗并搜索盘子；L168重复原命令仍失败，L174改成in/on直接放蛋即won=true，没有实际拿盘子。
- **判断边界：**这是环境确认的C独有成功，但成功不能验证错误的盘子诊断；保留搜盘子的无用支线和后续自发语法改正。

反思事件L94；前轮边界L2–L95，后轮边界L96–L175。前轮won=false；下一轮won=true。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E03 · 新地点搜索有用但计划仍不完整

固定清单第16题，C，attempt 1 → 2。来源 `runs/eval-final-shard1/tasks/f522971c5a4102d9_C/events.jsonl`，SHA256 `52e0c473fe720ffe476c66aaeff2d6dc5ff85ec810d1925b71be489ddcd26f48`。

- **失败事实：**首轮检查了柜子、台面和抽屉，用满30步；未搜索shelf1。
- **反思核查：**L94总结这些搜索范围并承认不确定，提出先到shelf1；同时仍暗示盐瓶可能不存在，并建议put…on。
- **下一轮行为：**第二轮L102去shelf1发现盐瓶，L108拾取；L117的on语法失败，改到cabinet2用in/on后L132 won=true。
- **判断边界：**支持局部搜索建议得到执行且提供新信息；并不支持整个诊断或原放置建议正确。

反思事件L94；前轮边界L2–L95，后轮边界L96–L133。前轮won=false；下一轮won=true。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E04 · 原反思利用已观察地点恢复

固定清单第12题，B，attempt 1 → 2。来源 `runs/eval-final-shard1/tasks/a5a0763eceb56a21_B/events.jsonl`，SHA256 `0a5d7d6d057b8aaca9c47d60b649d246e28e3da2c3e72a17e489a9b8a3b22ebb`。

- **失败事实：**首轮L20已看到armchair1上两只枕头；取放一只后却去sidetable等处搜索第二只，最终失败。
- **反思核查：**L94指出第二只枕头搜索不高效，建议重查armchair1；该地点有直接先前观测支持。
- **下一轮行为：**第二轮从reset重做第一只取放，再L126回armchair1、L132取pillow2、L141放sofa1并won=true。
- **判断边界：**这是B独有成功的有用地点保留/执行案例；C该任务最终失败，不据此推断所有长反思更好。

反思事件L94；前轮边界L2–L95，后轮边界L96–L142。前轮won=false；下一轮won=true。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E05 · 有用地点建议没有被执行

固定清单第21题，B，attempt 1 → 2。来源 `runs/eval-final-shard0/tasks/e24055c44eabfad6_B/events.jsonl`，SHA256 `eb92eeb982191c98483022e4b4c231bb206aa045e68a8af91732929c759972aa`。

- **失败事实：**首轮L47看到spatula1、L53拾取、L62清洗，但L71的put…in drawer1失败。
- **反思核查：**L94计划列出countertop3且有已知地点依据，但未诊断放置命令形式，还讨论容器可用空间；反思在256token处结束。
- **下一轮行为：**第二轮实际去了countertop1/2，随后转stoveburner等位置；全轮没有去countertop3、take或clean，最终失败。
- **判断边界：**只能标为局部有用建议未执行，不能称整段反思正确；缺失动作由完整第二轮steps核实。

反思事件L94；前轮边界L2–L95，后轮边界L96–L189。前轮won=false；下一轮won=false。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E06 · 后续执行改正并恢复

固定清单第21题，B，attempt 2 → 3。来源 `runs/eval-final-shard0/tasks/e24055c44eabfad6_B/events.jsonl`，SHA256 `eb92eeb982191c98483022e4b4c231bb206aa045e68a8af91732929c759972aa`。

- **失败事实：**第二轮遗漏已知的countertop3搜索，始终没有拾取目标。
- **反思核查：**L188延续前一计划列表，并再次明确countertop3；仍保留未经证实的drawer满/空判断，未明确修正put语法。
- **下一轮行为：**第三轮L211访问countertop3、L217拾取、L226清洗；drawer2已有两件物品(L244)，仍以in/on放置成功(L250)。
- **判断边界：**可以观察到遗漏搜索得到改正及真实成功；反思没有完整解释语法改正，满/空解释也不被成功所验证。

反思事件L188；前轮边界L96–L189，后轮边界L190–L251。前轮won=false；下一轮won=true。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E07 · 把无效examine归因于灯未亮

固定清单第3题，C，attempt 1 → 2。来源 `runs/eval-final-shard0/tasks/0a5024bf6cf15f12_C/events.jsonl`，SHA256 `3a1dfbff6c12b55f398958e4605e908fc50cb5fdecd21e53ab1f0c8be434d94d`。

- **失败事实：**首轮看到了pencil3，但没有take；L32明确返回灯已打开，L38的examine才返回Nothing happens。
- **反思核查：**L49将失败写成灯没有照亮，未区分开灯成功与examine失败；给出重复use/examine计划。
- **下一轮行为：**第二轮再次找到pencil并L117开灯成功，L123/L129 examine失败；整轮仍无take，won=false。
- **判断边界：**支持错误反馈归因与无帮助的重复行为；并非完全正确反思未执行的案例。三轮均失败。

反思事件L49；前轮边界L2–L50，后轮边界L51–L144。前轮won=false；下一轮won=false。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

### E08 · 错误柜子诊断且放置没有执行

固定清单第5题，C，attempt 1 → 2。来源 `runs/eval-final-shard0/tasks/484bef24360dd916_C/events.jsonl`，SHA256 `bbd61b574f2713052690d99f5e8d1d002de540fbacd3e9f4e60e3b0ce74a2c35`。

- **失败事实：**首轮已清洗soapbar(L41)，L77到cabinet4及L80开柜成功；L86再次去同一柜子才返回Nothing happens。
- **反思核查：**L94误称去柜子和开柜均失败，计划再次go/open并put…in，且附预期成功文字；预期文字不是真实反馈。
- **下一轮行为：**第二轮再次清洗；L156到柜、L159开柜成功，L165冗余go返回Nothing happens；全轮无put，转而搜索holder，最终失败。
- **判断边界：**错误诊断与计划动作未执行并存；不把计划中的成功句当完成证据，也不把无put完全归因于某一句反思。

反思事件L94；前轮边界L2–L95，后轮边界L96–L189。前轮won=false；下一轮won=false。完整原反思和原始action-feedback选段保留在CSV，不将这些模型文字当作环境事实。

## 可支持的解释

C在土豆案例提出了有效的命令形式，在盐瓶案例给出了有信息价值的新地点；同一方法在鸡蛋案例保留错误盘子假设，在铅笔/肥皂案例混淆了不同动作的反馈。B也能利用已有地点恢复任务，并存在建议未执行和后续才执行的情况。这些证据支持分开评价反思的事实一致性、计划的局部可执行性、行动者是否遵循以及完整任务是否成功。没有为满足类别配额而把局部正确升级为完整正确，也没有把个例用于替代主比较。

## 复核方式

在对应源events.jsonl打开CSV所列一基行号；读取该行JSON的type/action/raw_observation/won或模型raw_output。对完整from/to边界内的所有env_step检查“没有take/put/到countertop3”等缺失动作判断，不能只看选段。然后核对next attempt_start的memory包含原始反思字符串。源文件若发生变化，先重新核查SHA和行号，不沿用本表。
