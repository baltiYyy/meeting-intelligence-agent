# Meeting Benchmark 阶段一开发交接报告

## 1. 项目概况

上游目标是从会议转写生成纪要和行动项，最终支持写入飞书任务、在下次会议回顾未完成事项，以及跨会议沉淀决策知识。README 将工作称为“第三阶段第一轮评测驱动开发”，当前交付覆盖其中的**阶段一，单场合成会议的文本纪要与行动项离线评测**。数据集提供带段号的转写和参考标注，评测器接收外部预测和可选的人工语义审核记录。

| 状态 | 交付与证据 |
|---|---|
| 已实现并验证 | 从两批源数据确定性构建三份 JSONL，运行标注自检，校验预测结构，进行行动项匹配与计分，汇总纪要审核状态与指标，并通过 CLI 输出 JSON。现有 26 项单测全部通过，自检 0 错误，模拟预测跑通实际 CLI。 |
| 已实现，真实输出待验证 | 预测 JSONL 和审核 JSONL 的导入及评分接口可用。当前使用夹具与由标签派生的预测验证，真实模型的输出稳定性、语义成绩及审核一致性待验证。 |
| 计划中 | LLM Baseline 生成链路、真实预测的人工审核与正式 dev/test 评测。跨会议任务状态机、飞书任务写回、跨会议回顾与知识库、音频及多模态对齐、权限隔离、章节摘要均无当前实现。 |

## 2. 项目目录

交接后的项目完整目录如下，共 12 个文件。上游需求文件和 ZIP 快照位于项目目录外。

~~~text
meeting_benchmark/
├── README.md
├── build_dataset.py
├── datasets/
│   ├── action_labels.jsonl
│   ├── meetings.jsonl
│   └── summary_labels.jsonl
├── evaluation/
│   ├── evaluate.py
│   ├── test_evaluate.py
│   └── validate_annotations.py
├── reports/
│   └── stage1_handover.md
└── source/
    ├── __init__.py
    ├── cases_part1.py
    └── cases_part2.py
~~~

| 文件 | 用途与依赖 |
|---|---|
| [README.md](../README.md) | 记录飞书妙记字段映射、标注规范、审核签收、用法与规划。实际划分和自检能力以文件内容及实现为准，差异见第 3、5 节。 |
| [build_dataset.py](../build_dataset.py) | 导入两批源数据，统一字段，构造段号、模拟时长、参与者、标签 ID 和审核元数据，写入三份 JSONL。 |
| [source/__init__.py](../source/__init__.py)、[cases_part1.py](../source/cases_part1.py)、[cases_part2.py](../source/cases_part2.py) | Python 数据包、20 场基础样例、20 场扩充样例。源数据并列保存发言，以及编写的事实、任务、期限、证据序号和边界案例。 |
| [meetings.jsonl](../datasets/meetings.jsonl) | 每场一行的会议元数据与转写。后续模型生成的会议输入来自此文件。 |
| [summary_labels.jsonl](../datasets/summary_labels.jsonl)、[action_labels.jsonl](../datasets/action_labels.jsonl) | 各 40 行，分别保存纪要关键事实和确定行动项。行动项文件还记录用于审核定位的边界案例。 |
| [evaluate.py](../evaluation/evaluate.py) | 加载三份参考数据，读取外部预测与可选的审核文件，按划分输出离线成绩。 |
| [validate_annotations.py](../evaluation/validate_annotations.py) | 独立读入三份 JSONL，检查数据及标注的一致性并汇总统计。 |
| [test_evaluate.py](../evaluation/test_evaluate.py) | 用标准库 `unittest` 调用构建器、评测器和校验器，验证数据重建、计分、异常及 CLI 入口。 |
| [stage1_handover.md](stage1_handover.md) | 本次交接报告。 |

数据流为 `source/*.py → build_dataset.py → datasets/*.jsonl`。校验器与评测器分别读取产物，评测器还读取外部 `predictions.jsonl` 和可选的 `judgments.jsonl`。评测器与校验器没有模块调用关系，运行评测也不会自动做完整的标注自检。项目使用 Python 标准库，本次在 Windows PowerShell、Python 3.10.11 上验证。

## 3. 数据集与标注

### 3.1 规模与划分

下表来自标注自检与按 JSONL 实际划分重新统计的结果。`speakers=108` 为跨会议去重后的参与者姓名数。会议日期为 2026-12-07 至 2027-03-19，每场 3–18 段转写。

| 划分 | 会议 | 转写段落 | 纪要关键事实 | 确定行动项 | 边界案例 |
|---|---:|---:|---:|---:|---:|
| dev | 24 | 208 | 128 | 55 | 29 |
| test | 16 | 156 | 93 | 40 | 25 |
| 合计 | 40 | 364 | 221 | 95 | 54 |

- **dev** 为 M001、M003、M004、M006、M008、M010、M012、M013、M015、M017、M019、M020、M021–M032。
- **test** 为 M002、M005、M007、M009、M011、M014、M016、M018、M033–M040。
- 5 场无确定行动项，分别为 M004、M011、M017、M020、M023。95 项中，2 项负责人为 `null`，13 项绝对日期为 `null`，其中 10 项的原文期限也为 `null`。
- 边界案例按类别分为 `candidate` 16、`proposal` 11、`conditional` 18、`existing_event` 9。它们不进入行动项参考正例集合。

评测器依据 `meetings.jsonl` 的 `split` 字段选择会议。README 两处将冻结范围写为 M033–M040，只列了第二批的留出数据。本报告的划分清单以实际文件为准。 [会议数据](../datasets/meetings.jsonl)、[评测划分逻辑](../evaluation/evaluate.py#L384)、[复核说明](../README.md#5-标注状态与复核记录)

### 3.2 来源与数据结构

- **来源**。40 场均为合成会议，发言、姓名和业务情境来自 Python 源文件。README 记载导师提供的飞书妙记页面样例用于字段设计。当前目录只有合成文本及标签，无原页面、真实录音或独立 ASR 结果。第一批 M001–M020 统一使用合成日期 2026-12-07，构建器补入时分。第二批 M021–M040 显式给定日期和时分，涵盖跨月、跨年、改期、取消和模糊期限等情形。 [源数据](../source/)、[字段映射](../README.md#1-从飞书妙记样例对齐到的数据结构)
- **会议输入**。`meeting_id` 关联三份数据。其余字段为 `split`、`source`、`title`、`meeting_date`、`meeting_time`、`timezone`、`duration_seconds`、`owner`、`participants` 和 `transcript`。`owner` 取首位发言人，`participants` 按首次发言去重。每段含 `segment_id`、`start_seconds`、`speaker`、`text`。段号在每场从 `S001` 开始。构建器按去掉空白后的字符数估时，每段 `max(3, round(字符数 / 4.5))` 秒，再加 1 秒生成下一段起点和总时长。 [构建器](../build_dataset.py#L43)
- **纪要标注**。每行包含 `meeting_id`、`review_status`、`reviewed_by`、`reviewed_at`、`label_version` 与 `key_facts`。每个事实由 `fact_id`、`fact`、`evidence_segment_ids` 表示。关键事实用于判断预测纪要是否准确覆盖事实、决定、条件及相应语气，参考侧保存的是事实点集合。 [纪要标签](../datasets/summary_labels.jsonl)
- **行动项标注**。使用相同的会议键和复核元数据。`action_items` 中每项包含 `action_id`、`task`、`assignee`、`deadline_raw`、`deadline_date`、`evidence_segment_ids`。明确决定执行但负责人未定时允许 `assignee=null`。原文期限从证据中逐字保留，能定位到某个日期时才填 `deadline_date`。标注以 `Asia/Shanghai` 的会议日期及明确事件日期为锚点，周一至周日为一周。模糊期限保留原文，日期为空。没有约定期限时两个期限字段为空。日期存于源标注，构建器及评测器均无自然语言期限解析。`boundary_cases` 另存 `boundary_id`、`label`、`description`、`evidence_segment_ids`，对应候选、建议、条件承诺、既有安排的更新或取消。标签 ID 和证据引用均限本场。 [行动项标签](../datasets/action_labels.jsonl)、[标注规范](../README.md#4-标注规范)

### 3.3 三个完整 JSON 样本

三个对象均来自对应 JSONL 的第 10 行（dev 场次 M010），仅调整排版。该场次有一项明确承诺的授权核实任务，取消原推文发布则记录为既有安排变化。

**原始会议 · datasets/meetings.jsonl**

~~~json
{
  "meeting_id": "M010",
  "split": "dev",
  "source": "synthetic",
  "title": "运营活动暂停",
  "meeting_date": "2026-12-07",
  "meeting_time": "10:00",
  "duration_seconds": 17,
  "timezone": "Asia/Shanghai",
  "owner": "孙安",
  "participants": ["孙安", "李澈"],
  "transcript": [
    {"segment_id": "S001", "start_seconds": 0, "speaker": "孙安", "text": "原本今天要发活动推文。"},
    {"segment_id": "S002", "start_seconds": 4, "speaker": "李澈", "text": "海报的授权还没确认，先别发。"},
    {"segment_id": "S003", "start_seconds": 8, "speaker": "孙安", "text": "好，原推文发布取消。"},
    {"segment_id": "S004", "start_seconds": 12, "speaker": "李澈", "text": "我联系版权方确认授权，今晚前回复。"}
  ]
}
~~~

**纪要标注 · datasets/summary_labels.jsonl**

~~~json
{
  "meeting_id": "M010",
  "review_status": "reviewed",
  "reviewed_by": "BALTI",
  "reviewed_at": "2026-12-18",
  "label_version": "1.0",
  "key_facts": [
    {"fact_id": "K01", "fact": "海报授权尚未确认", "evidence_segment_ids": ["S002"]},
    {"fact_id": "K02", "fact": "原推文发布取消", "evidence_segment_ids": ["S003"]},
    {"fact_id": "K03", "fact": "今晚前确认授权", "evidence_segment_ids": ["S004"]}
  ]
}
~~~

**行动项标注 · datasets/action_labels.jsonl**

~~~json
{
  "meeting_id": "M010",
  "review_status": "reviewed",
  "reviewed_by": "BALTI",
  "reviewed_at": "2026-12-18",
  "label_version": "1.0",
  "action_items": [
    {
      "action_id": "A01",
      "task": "联系版权方确认海报授权",
      "assignee": "李澈",
      "deadline_raw": "今晚前",
      "deadline_date": "2026-12-07",
      "evidence_segment_ids": ["S004"]
    }
  ],
  "boundary_cases": [
    {
      "boundary_id": "B01",
      "label": "existing_event",
      "description": "取消原推文发布",
      "evidence_segment_ids": ["S003"]
    }
  ]
}
~~~

### 3.4 标注复核与待确认事项

- **项目记录的人审结果**。两份标签共 80 行，均为 `reviewed`，`reviewed_by=BALTI`，`reviewed_at=2026-12-18`，`label_version=1.0`。README 和构建器记载本批 40 场已人工复核、无需改动。现有目录没有独立的逐条评审日志或第二审核人记录。本次核实签收字段和已有记录，未重新逐条签收标注。 [复核说明](../README.md#5-标注状态与复核记录)、[签收常量](../build_dataset.py#L33)
- **本次自动检查**。`validation_ok=true`、`error_count=0`。校验器检查会议 ID 集合对齐、日期和时间有效性、时长、说话人和证据引用、标签编号、复核信息、标签期限原文回链与期限日期不早于会议等约束。任务认领、指代、期限推导、边界分类和事实语气仍需人工判断。 [标注校验器](../evaluation/validate_annotations.py)
- **待确认**。现有标签无 `draft` 或登记在案的逐条待复核事项。需由负责人核定 README 冻结说明所指范围。真实模型生成后仍需审核行动项语义配对、纪要事实覆盖及原文不支持的陈述。审核者间一致性尚未测量，任务拆合、条件承诺、事实粒度和部分覆盖是需要统一的审核口径。

## 4. 评测体系

### 4.1 运行、输入和输出

从项目根目录运行，命令所用的预测、审核文件需预先准备。

~~~powershell
python -X utf8 -B evaluation/evaluate.py --predictions predictions.jsonl --judgments judgments.jsonl --split dev --output report.json
~~~

- `--predictions` 必填。预测 JSONL 一场一行，CLI 要求有效的 `meeting_id`，可用顶层键为 `meeting_id`、`summary`、`action_items`。`summary` 为非空字符串，`action_items` 为数组，允许 `[]`。每个行动项必须恰含 `task`、`assignee`、`deadline_raw`、`deadline_date`、`evidence_segment_ids` 五个键。`task` 为非空字符串，`assignee` 与 `deadline_raw` 为非空字符串或 `null`。`deadline_date` 可为 `null` 或有效的 `YYYY-MM-DD`，非空时须提供原文期限值。证据列表非空、无重复、只含本场存在的段号。顶层多余键会同时使行动项和纪要不合规，其余部分独立判定。
- `--judgments` 可选。审核 JSONL 以 `meeting_id` 关联预测，可分别提交行动项配对、纪要审核或两者。`action_matches` 是 `[参考 action_id, 预测数组零基索引]` 的列表。纪要的 `covered_fact_ids`、`claim_count`、`unsupported_claim_count` 必须同时出现。覆盖 ID 去重且属于本场参考，计数为非负整数，`unsupported_claim_count ≤ claim_count`，布尔值不充当整数。引用校验的分支限制见第 5.3 节。
- `--split` 支持 `dev`、`test`、`all`，默认 `dev`。划分外的已知会议不参与计分。读取接受 UTF-8 与 UTF-8 BOM，跳过空白行。非法 JSON、非对象行、非法或重复的 `meeting_id`，以及出现全数据集之外的会议 ID 均报错。
- `--output` 指定 JSON 文件，省略时打印到标准输出。顶层包含 `evaluator_version`（当前 `1.0`）、`split`、`reference_status`、`action` 和 `summary`。非空划分且两类参考标签全为 `reviewed` 时，`reference_status` 为 `human_reviewed`，其余为 `draft_until_human_review`。该字段表示参考标签的审核状态。两个计分分支均输出逐会议明细，行动项另有聚合的 `schema_error_counts` 和逐会议结构错误，纪要另有审核状态及原始计数。

### 4.2 行动项匹配与计分

1. 先校验每场行动项结构。缺失预测行或任何单项结构不合规时，整场按空预测处理，参考行动项全部计 `FN`，预测不贡献 `FP`，结构合规计数也不增加。空数组是合法输出。
2. 合法输出带 `action_matches` 时，以人工语义配对为准。参考 ID 必须有效，索引不得越界，双方各最多出现一次。显式提供 `[]` 代表零配对。配对后的字段错误计入字段诊断，不影响该配对的 `TP`。
3. 缺省 `action_matches` 时，`key()` 调用 `casefold()`，用正则 `[\W_]+` 删除非单词字符和下划线。`match()` 依参考顺序选取首个规范化文本完全相等的未匹配预测，并将其移除。本模式只比较 `task`，同义改写、描述范围变化及拆合任务需要人工判断。当前代码无嵌入、向量相似度、阈值或 LLM 语义裁判。

记每场 `M` 为匹配数、`P` 为结构校验后计入的预测项数、`G` 为参考确定行动项数。累计原始计数再计算 micro 指标。所有比例调用 `div()`，分母为 0 时返回 JSON `null`，其余用 `round(比值, 6)`。

| 指标 | 公式及分母 |
|---|---|
| `tp`、`fp`、`fn` | `ΣM`、`Σ(P−M)`、`Σ(G−M)`。一份合法重复预测只有一个副本可匹配，其余计 `FP`。 |
| `precision` | `TP / (TP + FP)`。 |
| `recall` | `TP / (TP + FN)`。 |
| `f1` | `2TP / (2TP + FP + FN)`。 |
| `schema_valid_rate` | `schema_valid_meetings / expected_meetings`。 |
| `matched_fields.{assignee,deadline_raw,deadline_date}.accuracy` | 去除字符串首尾空白后字段相等的配对数 / 全部已匹配对数。两个 `null` 算相等。各字段同时返回 `correct` 和 `total`。 |
| `matched_fields.evidence_exact.accuracy` | 证据段号集合完全相同的配对数 / 全部已匹配对数。证据顺序不影响比较。 |
| `matched_fields.evidence_any_overlap.accuracy` | 证据集合交集非空的配对数 / 全部已匹配对数。 |
| `matched_fields.deadline_date_on_gold_non_null.accuracy` | 参考日期非空且预测日期相等的配对数 / 参考日期非空的已匹配对数。 |
| `matched_fields.deadline_date_abstention_on_gold_null.accuracy` | 参考日期和预测日期均为 `null` 的配对数 / 参考日期为 `null` 的已匹配对数。 |

`boundary_cases` 不直接参加匹配或分类计分。模型将其抽成新增任务时，合法且未匹配的预测会计入 `FP`。报告没有输出配对列表或边界类别级错误统计。

### 4.3 纪要指标与人工评测边界

审核人对照会议转写与关键事实填写准确覆盖的参考 `K` ID，以及预测纪要中原子陈述总数、原文不支持或与原文冲突的陈述数。原文支持的额外陈述可增加 `claim_count`。程序只检查审核记录并聚合计数，未实现纪要拆句、事实判定和自动语义覆盖。

| 逐会议状态 | 判定 |
|---|---|
| `reviewed` | `summary` 合法并提供完整、通过校验的纪要审核记录。 |
| `unreviewed` | `summary` 合法，未提供纪要审核三字段。 |
| `missing_output` | 缺少会议预测行。 |
| `invalid_output` | 有预测行但纪要缺失、为空、类型不符，或行含多余顶层键。 |

记 `C` 为已审核行的覆盖事实总数，`R` 为已审核行的参考事实总数，`G` 为全部预期行的参考事实总数，`N` 为已审核纪要的陈述总数，`U` 为其中无原文支持的数量。比例与行动项使用同一 `div()`。

| 指标 | 定义 |
|---|---|
| `evaluated` | `reviewed` 会议数。 |
| `evaluation_complete` | 预期会议数大于 0 且所有预期会议均为 `reviewed`。零陈述审核行仍可达到完整性，其陈述分母为零时比例为 `null`。 |
| `summary_schema_valid_rate` | `(reviewed 会议数 + unreviewed 会议数) / 预期会议数`。 |
| `key_fact_coverage_on_reviewed_rows` | `C / R`。 |
| `key_fact_coverage_on_all_expected_rows` | `C / G`，缺失、无效与未审行均不贡献覆盖。评测不完整时为按已提供审核计算的下界。 |
| `factual_precision_on_reviewed_claims` | `(N − U) / N`。 |
| `unsupported_claim_rate` | `U / N`。 |

### 4.4 核心代码定位

| 职责 | 函数与文件 |
|---|---|
| 数据构建 | `iter_cases()`、`transcript_for()`、`build()`、`write_jsonl()`。 [build_dataset.py](../build_dataset.py) |
| 标注审计 | `validate()` 执行主流程，`_review_errors()`、`_evidence_errors()`、`_date_ok()` 检查局部约束，`main()` 输出报告。 [validate_annotations.py](../evaluation/validate_annotations.py) |
| 读入与调度 | `read()` 加载 JSONL，`load_split()` 选择划分并检查三份数据 ID 集合，`evaluate()` 校验与汇总，`main()` 处理 CLI。 [evaluate.py](../evaluation/evaluate.py#L384) |
| 行动项 | `item_errors()`、`action_schema_errors()` 做结构校验，`key()`、`match()` 配对，`actions()` 累计指标。 [evaluate.py](../evaluation/evaluate.py#L79) |
| 纪要与审核 | `summary_schema_errors()` 判断纪要结构，`_validate_judgment_record()` 校验审核字段，`summaries()` 判定状态和聚合。 [evaluate.py](../evaluation/evaluate.py#L142) |

## 5. 测试与验证

### 5.1 实际执行的测试和 CLI

以下命令从项目根目录执行，均返回退出码 0。

~~~powershell
python -X utf8 -B -m unittest discover -s evaluation -p 'test_*.py' -v
python -X utf8 -B evaluation/validate_annotations.py
~~~

| 验证 | 结果 |
|---|---|
| 数据与标注 `DatasetTests` | 6/6 通过，覆盖规模、划分、文件对齐、签收、日期样例及可复现构建。重建测试在内存中构造对象并与磁盘 JSONL 逐行比较，未重写数据文件。 |
| 行动项 `ActionEvaluationTests` | 9/9 通过。 |
| 纪要 `SummaryEvaluationTests` | 7/7 通过。 |
| 端到端 `EndToEndTests` | 4/4 通过。 |
| 标注自检 CLI | `validation_ok=true`，`error_count=0`。 |

另外通过 `EndToEndTests.perfect_outputs("dev")` 在临时目录构造 `predictions.jsonl` 与模拟 `judgments.jsonl`，并实际启动 CLI 进程两次。下列 `$td` 表示该临时目录，两次均退出 0，结果写在临时目录。

~~~powershell
python -X utf8 -B evaluation/evaluate.py --predictions "$td/predictions.jsonl" --split dev --output "$td/report.json" --judgments "$td/judgments.jsonl"
python -X utf8 -B evaluation/evaluate.py --predictions "$td/predictions.jsonl" --split dev --output "$td/report.json"
~~~

**模拟评测**。两次共用覆盖全部 24 场 dev 的预测夹具。行动项复制参考内容并移除 `action_id`，纪要统一使用占位文本“合成纪要文本”。有审核的运行由测试按参考数据构造配对和覆盖 ID，并将无原文支持的陈述数填为 0。

| 运行 | 行动项结果 | 纪要结果 |
|---|---|---|
| 提供模拟审核 | `TP=55, FP=0, FN=0`。精确率、召回率、F1、结构合规率均为 `1.0`。各已匹配字段准确率均为 `1.0`，参考日期非空分组 `47/47`，空日期保留分组 `8/8`。 | 审核 `24/24`，`evaluation_complete=true`，两个事实覆盖率均为 `128/128=1.0`，事实精确率 `1.0`，无支持陈述率 `0.0`。 |
| 省略审核 | 仍为 `TP=55, FP=0, FN=0`，精确率、召回率、F1、结构合规率为 `1.0`。默认精确匹配即可匹配复制的参考任务。 | 合规 `24/24`，全部 `unreviewed`，`evaluation_complete=false`。全量覆盖下界 `0.0`，已审核事实覆盖、事实精确率与无支持陈述率均为 `null`。 |

以上数据验证输入协议、审核分支和计分汇总。**真实模型评测本次未运行。项目内没有真实预测文件、模型输出审核记录或正式 dev/test 成绩。**

### 5.2 典型通过案例

| 用例 | 输入条件和已通过的预期 |
|---|---|
| `test_duplicate_false_positive` | M021 的 3 项正确预测再复制 1 项，得到 `TP=3, FP=1, FN=0`，`F1=0.857143`，结构合规率 `1.0`。 |
| `test_missing_prediction_row`、`test_empty_action_list_is_schema_valid` | M021 缺预测行或提交空数组都得到 `TP=0, FP=0, FN=3`。缺行不合规且精确率为 `null`，空数组合规。 |
| `test_invalid_item_voids_the_whole_action_output` | M021 单项缺字段，整场行动项清空，`TP=0, FP=0, FN=3`，记录逐会议结构错误。 |
| `test_wrong_assignee_accuracy` | 改错 M021 一个已匹配任务的负责人，仍有 3 个 `TP`，负责人准确率变为 `0.666667`。 |
| `test_manual_match` | 改写 M021 一项任务文本后，默认匹配得 2 个 `TP`。明确提供一对一配对后恢复到 3 个 `TP`、`F1=1.0`。重复预测索引、未知参考任务 ID 或布尔索引触发 `ValueError`。 |
| `test_deadline_and_evidence_diagnostics` | 两项夹具中，把空和非空的期限日期各改错一项，并改错一项证据。日期准确率和两个日期分组指标为 `0.0`，证据集合完全相等与任一重叠均为 `0.5`。 |
| `test_summary_partial_review_denominators` | M021、M022 仅审核 M021，已审核事实覆盖为 `6/6=1.0`，全量覆盖为 `6/15=0.4`，`evaluation_complete=false`。 |
| `test_summary_zero_claims_no_zero_division` | 合法纪要及审核中两种陈述计数均为 0，事实精确率和无支持陈述率均为 `null`。 |
| `test_added_coverage_on_dates` | 检查人工标注日期，M030 A01 跨年至 `2027-01-04`，M025 A03 的“面试完当天”对应 `2026-12-22`。此处验证读取到的标注值。 |
| `test_cli_roundtrip`、`test_read_rejects_bad_json_and_duplicate_ids` | 临时预测文件经 CLI 入口生成预期 JSON，坏 JSON 或重复会议行被拒绝。 |

### 5.3 已确认问题与指标限制

额外探针通过 `python -X utf8 -B -` 执行，调用项目现有函数，使用内存预测和临时数据副本。

| 问题 | 证据与影响 |
|---|---|
| 自检没有校验 `split` 枚举（已复现） | 临时数据副本中将 M001 的 `split` 改成 `oops`，`validate()` 仍返回 `validation_ok=true` 并统计 `oops: 1`。README 高估了自检的覆盖面。当前实际 24/16 划分经数据统计和单测确认。 [标注校验器](../evaluation/validate_annotations.py#L243) |
| 畸形嵌套标注可导致自检异常退出（已复现） | 临时副本中将首段转写对象换成字符串，`validate()` 在 `seg.get(...)` 抛出 `AttributeError`，无法得到结构化错误报告。影响新数据接入时的错误定位。 [标注校验器](../evaluation/validate_annotations.py#L131) |
| 预测结构对负责人、期限及原文回链的约束弱于标签（已复现） | 给 M010 预测填入非参会人、转写没有的原文期限和早于会议的有效日期，行动项仍结构合规。保留原任务文本时仍为 `TP=1`，字段不准确由对应诊断分反映。 [预测校验](../evaluation/evaluate.py#L79)、[标签校验](../evaluation/validate_annotations.py#L199) |
| 审核引用的上下文校验受计分分支限制（已复现） | M010 的合法预测配 `["A99", 999]` 触发 `ValueError`。若预测缺 `task`，同一配对不会触发 ID 和索引校验。dev 评测也接受形状正确但引用非法的划分外审核行。字段形状全局检查，配对引用只在合法行动项计分时检查，事实 ID 只在合法纪要的审核分支检查。 [行动项分支](../evaluation/evaluate.py#L248)、[纪要分支](../evaluation/evaluate.py#L323)、[评测入口](../evaluation/evaluate.py#L394) |
| 结构错误可能降低 FP（已复现） | M010 合法但不对应参考的一项预测计 `FP=1`，附加 `confidence` 使整场失效后变为 `FP=0`。比较模型需同时查看结构合规率、`FN` 和错误明细。 [行动项计分](../evaluation/evaluate.py#L237) |
| 签收元数据为构建器全局常量（代码确认） | `build()` 将固定日期、审核人和 `reviewed` 写入每行。之后直接更新源并重建时，新建或改动的标签会继承旧签收，缺少逐条审核状态迁移。当前批次的签收证据见第 3.4 节。 [数据构建](../build_dataset.py#L33) |

现有合成会议较短、时区单一、说话人姓名已知。真实 ASR 错字、抢话、说话人分离误差、跨时区、非参会负责人和长上下文均待验证。证据全等会惩罚额外的有效引用，任一重叠也可能接纳不完整证据。负责人、期限及证据分只统计已匹配项，需搭配召回率解读。报告不记录每场使用的匹配模式或人工配对覆盖率，混用人工和精确配对时需要保留审核文件以便追溯。

## 6. 后续开发条件

**当前离线计分已具备接入单 LLM Baseline 的条件。** 输入、预测与审核协议足以进行首次 dev 评测。真实模型端到端验证仍依赖生成模块、输出适配及人工审核流程。

| 待补模块或工作 | 接入条件 |
|---|---|
| 数据加载与提示词 | 按实际划分加载 `meetings.jsonl`，分别构造纪要及行动项提示词，保留会议日期、时区和段号，按 `meeting_id` 合并结果。参考标签只用于离线评测和人工审核。 |
| 模型调用与留档 | 提供模型客户端、调用配置、超时重试和失败记录，按会议保留原始响应，并记录模型版本、提示词版本和运行配置。 |
| 预测适配 | 解析模型响应并输出严格的预测 JSONL，保留原始和规范化结果。生成失败与真实的空行动项数组需要有明确的记录方式，运行元数据应单独保存，以满足评测器的顶层键限制。 |
| 人工语义审核 | 生成逐会议审核材料，记录任务一对一配对、事实覆盖及陈述计数，导出 `judgments.jsonl`。保持预测数组次序和版本，确保零基索引可复现。 |
| 正式评测 | 用 dev 获取首批结构指标、语义成绩和审核完成度。核定完整 test 清单后，在固定配置下执行留出评测并保存相应的预测、审核与报告。 |

首轮真实 dev 评测前，优先核定留出范围、隔离模型输入与参考标签、约定生成失败在预测数据中的表示。需要比较模型时，应明确每场使用的配对者和配对方式，并同时保留结构失效率。扩充数据前应处理全局签收常量及自检覆盖缺口。边界类别专项计分、独立语义裁判和真实噪声数据属于待规划工作。

**扩展性与耦合**。`actions()` 与 `summaries()` 接收按会议组织的内存字典，可分别测试或复用，外部生成器只需遵守 JSONL 数据契约。CLI 的 `load_split()` 固定读项目内的三份数据，当前无数据目录参数。构建器、标注自检、评测器和测试各自维护部分字段、日期和版本规则，调整 schema、时区或标签版本时涉及多处。证据及任务 ID 局限于单场，现有审核引用数组索引，跨会议状态追踪和预测重排后复用审核需要额外的稳定标识或映射。

## 7. 修改记录

### 7.1 可核实的文件变化

- **缺少初始版本基线**。项目与父目录均无法取得 Git 历史。上层 `meeting_benchmark.zip` 含项目的 11 个文件。交接前已按相对路径和逐文件字节比较 ZIP 与目录，新增、修改和删除均为 0。可用 ZIP 与交接前目录内容相同，无法据此列出真正初始版本至今的新增、修改和删除清单。
- **现有证据记录的演进**。源文件说明记录了 20 场基础样例和 20 场扩充样例。构建器注释记录本批标签由 `draft` 统一转为 `reviewed`。这些记录能确认数据与审核状态的演进，具体文件的历史变更顺序无法恢复。
- **本次交接**。相对可用 ZIP 快照，新增 `reports/stage1_handover.md` 一项，原有 11 个文件无修改、无删除。

### 7.2 主要设计决策及原因

| 决策 | 目的及可见影响 |
|---|---|
| 转写与两类参考标签分别存储 | 生成器可独立读取转写，评测端按会议 ID 关联参考数据。文件粒度便于复现、隔离标签和定位错误。 |
| 关键事实与行动项绑定转写段号 | 审核时可回看原文，检查期限逐字回链，统计预测的证据命中。段号稳定性依赖场内的转写顺序。 |
| 确定行动项与边界案例分别标注 | 保留讨论、附条件安排及既有事件变化供复核，同时限定当前评测的正例范围。 |
| 任务先配对再评价其他字段 | 将行动项漏提、多提与负责人、期限和证据错误分开衡量。默认文本匹配易于复现，人工配对可处理语义改写。 |
| 纪要语义交给人工，程序计算两种覆盖率 | 容纳不同措辞并基于转写查证。已审核行覆盖率描述已评部分，全量覆盖下界同时反映缺失与审核进度。 |
| 输出合规、参考签收和预测审核分别记录 | 审阅者可定位格式错误、参考状态与语义评估进度。`reference_status` 和 `evaluation_complete` 各有独立含义。 |

### 7.3 尚未解决

完整 test 冻结说明待确认，真实模型链路及正式评测结果待交付，审核者一致性待验证。预测和审核的校验缺口、复核签收的可追溯性及计分诊断限制见第 5.3 节。本次交付范围为阶段一交接文档。
