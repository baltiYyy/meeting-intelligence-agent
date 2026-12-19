# Meeting Intelligence Agent — Benchmark

第三阶段第一轮评测驱动开发。**本评测只覆盖阶段一：单场会议的纪要生成评测 + 行动项抽取评测。**
不调用模型、飞书接口，也没有实现 Agent；目录里没有正式模型评测成绩。

数据结构和元数据对齐飞书妙记页面样例；评测器带独立结构校验与诊断指标；
全部标注已人工复核。

## 0. 一览（由 `evaluation/validate_annotations.py` 实测）

| 项目 | 数值 |
|---|---|
| 会议 | **40**（dev 24 / test 16，ID：M001–M040） |
| 转写段落 | **364** |
| 纪要参考关键事实 | **221** |
| 确定行动项 | **95**（dev 55 / test 40） |
| 边界案例 | **54**（candidate 16 / proposal 11 / conditional 18 / existing_event 9） |
| 无确定行动项的会议 | **5** |
| 标签状态 | **80 / 80 行 reviewed**（人工复核：2026-12-18，reviewed_by=BALTI） |
| 会议日期 | **2026-12-07 ～ 2027-03-19**，覆盖周一至周六、月末/年末、跨年、跨月 |

数据由两批合成会议组成，合在一起就是一个完整数据集：
- **M001–M020**：20 场基础场景，全部日期为 2026-12-07；
- **M021–M040**：20 场扩充场景，含跨年/跨月/周六会议、改期、取消、多任务、模糊期限等更丰富的情形。

实际划分（以 `meetings.jsonl` 的 `split` 为准）：
- **test 16 场**：`M002、M005、M007、M009、M011、M014、M016、M018、M033–M040`；
- **dev 24 场**：其余会议（`M001、M003、M004、M006、M008、M010、M012、M013、M015、M017、M019–M032`）。

全部内容为**合成虚构数据**。导师提供的飞书妙记页面样例只用于确认字段与数据结构，
没有把真实会议内容、人名或业务数字写进数据集。
所有时间戳是由文本长度估算的模拟值，不是音频测量结果。

## 1. 从飞书妙记样例对齐到的数据结构

### 1.1 页面里实际观察到的东西

- 速览元数据：纪要标题、会议开始时间（本地时间）、时长、所有者/创建时间（“会议信息”）。
- `智能纪要`：一段总览 + 层级分节要点（问题/方案/进展/后续安排等），末尾带“智能纪要由 AI 生成，请谨慎使用”。
- AI 抽取的待办：每条是“负责人动作描述 + `mm:ss` 时间戳”，可回跳到原音频位置。
- `章节纪要`：按 `mm:ss` 起始时间切的章节标题与章节摘要。
- `文字记录`：每段是发言人真实姓名 + `mm:ss` 起始时间 + 该段转写文本；开头有“发言人 (N)”列表。
- 底部是播放器（进度、倍速等），属于界面控件，不是标注数据。

### 1.2 字段映射

| 飞书妙记页面 | 数据集字段 | 说明 |
|---|---|---|
| 标题 | `meetings[].title` | |
| 会议开始日期/时刻 | `meeting_date` + `meeting_time` + `timezone` | 本数据集统一 `Asia/Shanghai`，`meeting_time` 为 `HH:MM` |
| 时长 | `duration_seconds` | 由模拟发言时长求和 |
| 所有者/创建时间 | `owner` | 合成数据取首位发言人；真实妙记中所有者未必是发言人，仅作元数据不参与计分 |
| 发言人 (N) | `participants[]` | 由转写去重得到 |
| 文字记录每段发言人 | `transcript[].speaker` | |
| 文字记录 `mm:ss` 起点 | `transcript[].start_seconds` | 整数秒；前端可自行格式化为 `mm:ss` |
| 文字记录每段正文 | `transcript[].text` | |
| —（评测内部证据锚点） | `transcript[].segment_id` | `S001…`，对应真实妙记里“某段话”，用于证据引用与回跳 |
| 智能纪要的总览、分节要点 | `summary_labels[].key_facts[]` | 不要求模型复刻飞书排版；用原子关键事实做人工语义审核 |
| 智能纪要抽取的待办 | `action_labels[].action_items[]` | `task / assignee / deadline_raw / deadline_date / evidence_segment_ids` |
| 章节边界与章节摘要 | 未纳入本数据集标注 | 音频章节划分/章节摘要是后续多模态或单独任务 |
| 播放器控件 | 不建模 | |

### 1.3 有意保留的差异与后续扩展

- `start_seconds` 是整数秒起点；`duration_seconds` 由模拟发言时长求和。
- 没有音频/ASR 错字/说话人分离噪声；真实“说话人 1/2/3 → 真实姓名”的映射在合成数据里是预先确定的。
- 真实会议可能很长、多人抢话、姓名与称谓混用；本数据集会议较短且模型输入里已有真实姓名，后续再扩充。
- 负责人仅覆盖“本会议参与者或 null”；“把任务指派给未参会的同事”暂未纳入。
- 大纲/章节、飞书任务写回、生命周期、多模态、权限隔离均不在本评测范围。

## 2. 目录

```
meeting_benchmark/
├─ README.md
├─ build_dataset.py                 # 数据源 -> datasets/*.jsonl（确定性可复现）
├─ datasets/
│  ├─ meetings.jsonl                # 40 场会议输入（不含任何标签）
│  ├─ summary_labels.jsonl          # 221 条关键事实标注（reviewed）
│  └─ action_labels.jsonl           # 95 个确定行动项 + 54 个边界案例（reviewed）
├─ evaluation/
│  ├─ evaluate.py                   # 评测器
│  ├─ test_evaluate.py              # 30 个单测（数据/校验/计分/CLI/畸形数据回归）
│  └─ validate_annotations.py       # 标注/数据结构一致性自检
└─ source/
   ├─ __init__.py
   ├─ cases_part1.py                # M001–M020：20 场基础场景
   ├─ cases_part2.py                # M021–M040：20 场扩充场景
   └─ review_records.json           # 逐会议人工复核记录（没有记录的新会议默认 draft）
```

## 3. 数据结构

### 3.1 会议输入 `datasets/meetings.jsonl`

一行一场；**模型输入只有这一个文件的对应行，不得把任何标签文件传入提示词**。
下面为节选示例（完整行以文件为准）：

```json
{"meeting_id":"M030","split":"dev","source":"synthetic","title":"数据报表需求","meeting_date":"2026-12-30","meeting_time":"10:00","duration_seconds":86,"timezone":"Asia/Shanghai","owner":"柳青","participants":["柳青","施远","穆宁"],"transcript":[{"segment_id":"S001","start_seconds":0,"speaker":"柳青","text":"新年的销售看板，我们需要按周看复购率，现在系统里只能看月度的。"}]}
```

约束（`validate_annotations.py` 自动检查）：`meeting_id` 唯一；`split` 只能 `dev`/`test`；
`meeting_date` 是有效日期；`meeting_time` 是 `HH:MM`；`timezone` 统一 `Asia/Shanghai`；
`owner` 与每段 `speaker` 必须在 `participants`；`segment_id` 顺序 `S001…`；
`start_seconds` 非负且严格递增、小于 `duration_seconds`；每段 `text` 非空。

### 3.2 纪要标注 `datasets/summary_labels.jsonl`

```json
{"meeting_id":"M021","review_status":"reviewed","reviewed_by":"BALTI","reviewed_at":"2026-12-18","label_version":"1.0","key_facts":[{"fact_id":"K01","fact":"星河物流投诉月度报表导出缺少两列，影响财务对账","evidence_segment_ids":["S001"]}]}
```

- `key_facts` 是参考关键事实点，不是唯一标准纪要文本；不要求措辞一致。
- `evidence_segment_ids` 非空、不重复、必须在本会议内；当前每条事实都至少有 1 条证据。
- `review_status` 为 `reviewed` 时必须同时有非空的 `reviewed_by` 与有效日期 `reviewed_at`（自检强制）。

### 3.3 行动项标注 `datasets/action_labels.jsonl`

下面为节选示例（只截取 A01/B01，实际行包含全部行动项与边界案例）：

```json
{"meeting_id":"M022","review_status":"reviewed","reviewed_by":"BALTI","reviewed_at":"2026-12-18","label_version":"1.0","action_items":[{"action_id":"A01","task":"实地考察年会场地并反馈","assignee":"魏然","deadline_raw":"明天","deadline_date":"2026-12-12","evidence_segment_ids":["S002"]}],"boundary_cases":[{"boundary_id":"B01","label":"conditional","description":"若场地22号前确定，由魏然洽谈设备租赁","evidence_segment_ids":["S009"]}]}
```

- `action_id` 顺序 `A01…`；`boundary_id` 顺序 `B01…`（复核定位用，评测不读）。
- `label_version` 为 `1.0`；`review_status`：`reviewed`（人工已复核）或 `draft`（待复核）。
- `assignee` 为 `null` 或本会议 `participants` 中的姓名。
- `deadline_raw` 为 `null` 或**在引用证据原文中逐字出现**的期限文本；
  `deadline_date` 为 `null` 或有效 `YYYY-MM-DD`，且非空时 `deadline_raw` 必须非空；不得早于会议日期。

## 4. 标注规范

1. **确定任务（正例）**：存在明确执行决定、第一人称承诺/主动认领、或明确任务分配且被接受。
   负责人未定但会议明确“决定了要做”也可为正例，`assignee=null`（如 M016、M034 埋点方案）。
   仅讨论、愿望、已完成事项、单纯事实/要求不创建新任务。
2. **边界案例（不计正例、不自动创建任务）**：
   - `candidate`：被提出但未明确决定/承诺，或负责人与推进方式都未定（如“先记下来，谁来定还没说”）；
   - `proposal`：有人建议/询问是否要做，未被接受或明确暂不决定；
   - `conditional`：承诺或动作附带条件（“如果…就…”），本阶段只作为边界案例；
   - `existing_event`：既有任务/安排的更新、延期、取消，不是新承诺（如取消原定发布、回访推迟）。
3. **任务描述**：去掉背景噪声，但保留动作、对象、重要产出；同一交付物的重复提及合并，独立交付分开。
   同一人多个独立交付分别列行动项（如 M022 魏然：考察场地 / 整理签到表）。
4. **负责人**：只取明确承诺、分配或上下文可证实的指代；无明确负责人为 `null`；不使用“大家/我们”硬凑一个人。
   正例负责人必须是本会议参与者；任务指派给未参会人员暂不纳入。
5. **期限**：
   - `deadline_raw` 保留原文期限（在引用证据中逐字出现）；
   - `deadline_date` 仅当能从会议日期与明确事件日期推导到“某一天”时填写，按 `Asia/Shanghai`，**周一至周日为一周**。
   - “明天/后天/今天”按会议日期加天；“本周X/这周X”取本周对应日；“下周X”取下一周对应日；
     “今晚前/今天下班前/明天中午前/周四下午”等只保留日期粒度，`deadline_date` 落到对应日（不编码时刻）。
   - 相对某个已确定的未来事件：“上线当天”“面试完当天”“培训当天”“面试前一天”在事件日期明确时也落成绝对日期。
   - **模糊范围不强行选某天**：`下周`、`这两天`、`最迟下周` 等保留原文，`deadline_date=null`。
   - 没有约定时间则两个期限字段均为 `null`；绝不能把“没有说”编造成日期。
6. **证据**：`evidence_segment_ids` 非空、不重复、只能引用本会议段号；可多段，覆盖原文出现处。
7. **纪要事实**：对事实、决定、风险、建议、条件保持正确语气；目标/承诺不能写成已完成事实（如“希望能降到两秒”≠已承诺/已达成）。
8. **阶段边界**：模型输入仅 `meetings.jsonl` 单行、不含标签；纪要与行动项分别生成/计分。
   暂不评生命周期、多模态、权限。
9. **版本与复核**：`label_version="1.0"`；只有人工逐条对照原文确认后才可把 `review_status` 由 `draft` 改为 `reviewed`，并记录 `reviewed_by`、`reviewed_at`。

## 5. 标注状态与复核记录

- **已人工复核**：2026-12-18，审核人 **BALTI** 看完全部 40 场标注，确认无需修改。
  两份标签文件共 80 行（40 条纪要标签 + 40 条行动项标签）全部为 `review_status="reviewed"`。
  逐会议记录保存在 `source/review_records.json`；`build_dataset.py` 按 `meeting_id` 读取，未来新增而未登记的会议会自动是 `draft`。
- **test 共 16 场（`M002、M005、M007、M009、M011、M014、M016、M018、M033–M040`）已冻结**：
  只用于最终留出评测，不能用来看错误、调提示词或改标签来配合预测。
- 复核确认的两个口径（保持）：
  - 无负责人但明确决定执行的正例保持 `assignee=null`（如 M016、M034 A04）；
  - “最迟下周”“下周”“这两天”等模糊期限保留 `deadline_raw`，`deadline_date=null`（如 M019 A01、M036 A05、M037 A02）。

## 6. 评测口径（`evaluation/evaluate.py`）

### 6.1 预测文件 `predictions.jsonl`

一行一场会议；**只允许 `meeting_id`、`summary`、`action_items` 三个顶层键**，带标签或任何多余键都会使该行结构不合规。

```json
{"meeting_id":"M021","summary":"模型生成的纪要文本","action_items":[{"task":"修复月度报表导出缺失的两个字段","assignee":"沈遥","deadline_raw":"今天下班前","deadline_date":"2026-12-08","evidence_segment_ids":["S003"]}]}
```

行动项必须是恰好包含 `task / assignee / deadline_raw / deadline_date / evidence_segment_ids` 的对象：
`task` 非空字符串；`assignee` 非空字符串或 `null`；`deadline_raw` 非空字符串或 `null`；
`deadline_date` 为合法 `YYYY-MM-DD` 或 `null`（非 `null` 时 `deadline_raw` 不能为 `null`）；
`evidence_segment_ids` 非空、无重复、全部为本会议真实段号。多/少字段、空字符串、非法日期、重复证据都算结构不合规。

审核文件 `judgments.jsonl`（对模型输出的后评测语义判断，数字仅为格式示例，非真实结果）：

```json
{"meeting_id":"M021","action_matches":[["A01",0],["A02",1],["A03",2]],"covered_fact_ids":["K01"],"claim_count":2,"unsupported_claim_count":1}
```

- `action_matches`：参考 `action_id` → 预测数组零基索引的一对一匹配；可只给行动项审核而不给纪要字段，反之亦可。
  缺 `action_matches` 时，行动项退回去标点文本完全匹配的临时基线（同义改写会低估）。
  **行动项语义匹配依赖人工审核的 `action_matches`**；没有引入 LLM-as-a-judge，文本完全匹配基线不能当作语义准确率。
- 纪要审核三字段 `covered_fact_ids`、`claim_count`、`unsupported_claim_count` 必须**同时出现**：
  `covered_fact_ids` 是模型准确覆盖的参考 `K` id 子集（无重复）；`claim_count` 为预测纪要中原子事实总数（非负整数）；
  `unsupported_claim_count` 为原文不支持或与原文冲突的原子事实数（0≤它≤`claim_count`）。
- 审核文件含未知会议 ID、非法字段、未知键、非整数/布尔冒充整数、越界覆盖或重复 id 直接报错。
- 只给 `--split dev` 时只评 dev 的会议；预测/审核里出现非本划分的已知会议行会被忽略（可同时提交全量预测文件）。
- 审核文件用于评估**模型输出**，不是标注的复核状态；标注是否已人工复核由 `datasets/*_labels.jsonl` 的 `review_status` 记录。

### 6.2 行动项指标

对每个划分内会议：先校验 `action_items` 结构。**整份会议的 `action_items` 只要有一项不合规，该会议不产生 TP
（全部参考项计 FN），`action_items` 数组里的每条预测（包括其余形状正确的项与非法项）都计 FP**，结构合规率该会议为 0；
该会议的 `summary` 仍可单独计分。
缺失预测行、或 `action_items` 不是数组时，预测条数按 0 计（不增加 FP）。空数组 `[]` 是合法输出。
未知 `meeting_id`、非法 JSON、重复行直接报错。

**生成失败与合法“无行动项”要分开看**：缺失预测行 / 结构不合规的会议在 `schema_valid_rate`、`per_meeting[].valid_output`、
`per_meeting[].schema_errors` 与 `schema_error_counts` 中可识别；合法空数组 `action_items: []` 计入
`valid_empty_output_meetings`、不会计入 `missing_prediction_meetings`（结构仍合规）。接入 LLM 时应把 API 调用失败记录为缺失行/错误状态，
而不是伪造空数组。

| 指标 | 定义 |
|---|---|
| `tp / fp / fn` | 一对一匹配数；重复预测计 FP；未匹配的参考计 FN |
| `precision / recall / f1` | micro；分母 0 时为 `null` |
| `schema_valid_rate` | 行动项结构合规的会议数 / 预期会议数（**仅行动项**） |
| `missing_prediction_meetings` | 完全没有预测行的会议数（区别于模型合法输出空行动项） |
| `valid_empty_output_meetings` | 结构合规且 `action_items` 为空数组的会议数 |
| `matched_fields.<field>.accuracy` | 仅在已匹配行动项上：值（首尾空白去除后）严格相等占比；证据为集合严格相等 |
| `matched_fields.assignee / deadline_raw / deadline_date` | 含缺失值 `null` 的判断：双方均为 null 算正确 |
| `matched_fields.evidence_exact` | 预测证据集合 == 参考证据集合 |
| `matched_fields.evidence_any_overlap` | 证据集合至少有一个共同段号（诊断用，不替代严格分） |
| `matched_fields.deadline_date_on_gold_non_null.accuracy` | 参考期限日期**非空**的已匹配项中，预测日期完全正确的占比 |
| `matched_fields.deadline_date_abstention_on_gold_null.accuracy` | 参考期限日期**为空**的已匹配项中，预测也保持 `null` 的占比（不把模糊期限编成日期） |

### 6.3 纪要指标

纪要不假装字符串匹配能判断语义；**缺少人工语义审核就不出完整成绩**。每场会议状态唯一：

- `reviewed`：有合法非空 `summary` 且有完整纪要审核三字段；
- `unreviewed`：有合法 `summary`，但没有纪要审核字段；
- `missing_output`：没有该会议预测行；
- `invalid_output`：有预测行但缺 `summary`、为空、非字符串，或预测行带多余顶层键。

| 指标 | 定义 |
|---|---|
| `evaluation_complete` | 所有预期会议均为 `reviewed` 才为 `true`；缺预测/空输出/未审核均为 `false` |
| `summary_schema_valid_rate` | (`reviewed`+`unreviewed`) / 预期会议数，即非空合法纪要占比；**与行动项合规率分开** |
| `evaluated` | `reviewed` 会议数 |
| `key_fact_coverage_on_reviewed_rows` | Σcovered / Σgold_facts，只累计已审核行；未审核/缺输出不放进分母 |
| `key_fact_coverage_on_all_expected_rows` | Σcovered / Σ全部预期会议的gold_facts；未审核/缺失按未覆盖计 0。**仅当 `evaluation_complete=true` 时才是完整覆盖；否则是下界** |
| `factual_precision_on_reviewed_claims` | (Σclaim_count − Σunsupported) / Σclaim_count，只累计已审核行；claims=0 时为 `null` |
| `unsupported_claim_rate` | Σunsupported / Σclaim_count；claims=0 时为 `null` |

`action.schema_valid_rate` 只衡量行动项结构，`summary.summary_schema_valid_rate` 只衡量纪要输出存在且非空。
报告顶层 `evaluator_version="1.0"`，并给出 `reference_status`：划分内标签全部为 `reviewed` 时是 `"human_reviewed"`，否则是 `"draft_until_human_review"`；当前两份标注均为 `reviewed`，所以正常报告应为 `"human_reviewed"`。

`action` 还提供 `schema_valid_meetings`、`expected_meetings`、`schema_error_counts`、`per_meeting[].schema_errors` 及 `evidence_any_overlap`、`deadline_date_on_gold_non_null`、`deadline_date_abstention_on_gold_null` 诊断字段；`summary` 提供 `expected_meetings`、`status_counts`、`reviewed_claims`、`reviewed_gold_facts`、`covered_facts`、`unsupported_claims` 与逐会议 `per_meeting` 明细。

## 7. 如何执行（Python 3.10+，零第三方依赖）

在项目根目录 `meeting_benchmark/`：

```sh
# 1) 重新生成数据（改 source 后；日常只读不用跑）
python build_dataset.py

# 2) 标注/数据自检：结构、证据引用、日期格式、期限原文逐字回链、复核签名字段等
python evaluation/validate_annotations.py

# 3) 运行 30 个单元测试（含全 dev 完美预测的端到端计分、畸形数据容错回归）
python -m unittest discover -s evaluation -v

# 4) 第一次真实 baseline 的评测（文件名按实际修改；judgments 需要人工语义审核）
python evaluation/evaluate.py --predictions predictions.jsonl --judgments judgments.jsonl --split dev --output report.json
```

`build_dataset.py` 从 `source/cases_part1.py`（M001–M020）、`source/cases_part2.py`（M021–M040）与
`source/review_records.json`（逐会议复核记录）确定性生成三个 JSONL；单测会核对源生成结果与磁盘 JSONL 完全一致。
改标注时改对应 source 文件后运行 `python build_dataset.py`，再跑自检与单测。
自检器会校验 `split` 只能是 `dev`/`test`；畸形字段/嵌套值会汇总进错误清单（返回非零退出码），不会让校验器直接崩溃。

## 8. 当前结果、已知限制与下一步

**已有**：40 场（M001–M040）、364 段转写、221 条关键事实、95 个行动项、54 个边界案例；
全部标签人工复核通过（reviewed）；`validate_annotations.py` 自检 0 错误；评测器与 30 个单测通过。
用“全 dev 参考行动项作为预测”的 exact-oracle 只用于验证计分链路能达到 1.0，**这不是模型成绩，不能对外报告为 Agent 效果**。

**已知限制**：
- 合成会议较短（每场 3–18 轮），措辞干净，无真实 ASR 噪声、口音、抢话、多语种；
- 所有会议同属一个时区（Asia/Shanghai），相对日期只到日期粒度（不含具体钟点与时间比较符）；
- 证据严格相等会惩罚“多引了一段合理证据”，故提供 `evidence_any_overlap` 诊断但主口径仍严格；
- 行动项语义匹配依赖人工审核的 `action_matches`；无人工对齐时只能用去标点文本完全匹配的临时基线（同义改写会被低估），无 LLM judge；
  `deadline_date_on_gold_non_null` 与 abstention 指标均只在已匹配项上算；
- 纪要 `claim_count` 依赖人工语义审核判断，目前为单审核人，尚未做双人一致性校验；
- 没有覆盖跨会议的任务状态机、飞书任务写回、多模态对齐、权限隔离、章节摘要。

**下一步（按顺序）**：
1. 保持 test 的 16 场（见第 5 节清单，含 M033–M040）冻结，仅用 dev 接一个单 LLM baseline：纪要与行动项独立生成、保存原始预测，不把标签放进提示词；生成失败记录为缺失行，不要当成空行动项。
2. 对 dev 的模型输出做人工语义对齐（填写 `judgments.jsonl`），产出逐会议错误案例与总指标。
3. 根据 dev 错误补数据：长会议、改期/换负责人/取消后重提、姓名与称谓、更多日期边界。
4. 再建专项标注：跨会议回顾与任务状态机（更新/完成/取消/逾期）、飞书任务字段映射；最后才是多模态与权限。
