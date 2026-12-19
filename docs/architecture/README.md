# Meeting Intelligence Agent 架构评审

**v0.3 · 最终评审修订，待导师确认**

本目录用于评审会议纪要、行动项写回、任务追踪、会前回顾和决策知识关联的设计。现有实现为单场会议的文本 Benchmark，数据集、参考标注和评测器继续按原入口使用。

| v0.3 评审材料 | 评审内容 |
| --- | --- |
| [导师评审摘要](v0.3/mentor_review.md) | 已完成事项、五个技术难点、实测依据及决策优先级 |
| [架构设计 v0.3](v0.3/architecture_design_v0.3.md) · [变更记录](v0.3/architecture_changelog.md) | 四类操作、审核暂停与恢复、同步顺序、权限与候选验收 |
| [业务闭环](v0.3/01_business_workflow.drawio) · [系统分层](v0.3/02_system_architecture.drawio) | 首期闭环、独立保存、前后端调用与权限边界 |
| [Agent 工作流](v0.3/03_agent_workflow.drawio) · [任务状态机](v0.3/04_task_state_machine.drawio) | 检查点、人工再审核、任务重开、失序与未知结果对账 |

## v0.2 历史材料

| v0.2 评审材料 | 评审内容 |
| --- | --- |
| [导师评审摘要](v0.2/mentor_review.md) | 五个技术难点、POC 证据和待确认事项 |
| [架构设计 v0.2](v0.2/architecture_design_v0.2.md) · [变更记录](v0.2/architecture_changelog.md) | 接口边界、实施候选与验收计划 |
| [业务闭环](v0.2/01_business_workflow.drawio) · [系统分层](v0.2/02_system_architecture.drawio) | 首期闭环、手动降级及飞书接入边界 |
| [Agent 工作流](v0.2/03_agent_workflow.drawio) · [任务状态机](v0.2/04_task_state_machine.drawio) | 授权审核、异常恢复及任务重开 |

## v0.1 历史材料

| 文件 | 评审重点 |
| --- | --- |
| [architecture_design_v0.1.md](architecture_design_v0.1.md) | 设计正文、候选选型、开发里程碑及九项待确认问题 |
| [01_business_workflow.drawio](01_business_workflow.drawio) | 会前、会中、会后业务闭环，以及新建任务与更新历史任务的分流 |
| [02_system_architecture.drawio](02_system_architecture.drawio) | 系统分层、飞书边界、横切能力及现有 Benchmark 与 AI 模块的离线评测关系 |
| [03_agent_workflow.drawio](03_agent_workflow.drawio) | 并行推理、结构校验、人工审核、权限复核、业务执行与同步恢复 |
| [04_task_state_machine.drawio](04_task_state_machine.drawio) | 本地审核与业务状态、触发事件、幂等写入及飞书同步状态 |

三个版本各自保留设计正文与原始图纸。现行评测入口见 [Benchmark README](../../meeting_benchmark/README.md)。

在 diagrams.net 选择“文件 → 打开”并选取对应版本的 `.drawio` 文件。节点、连线和标签均可独立编辑。评审结论可记入 v0.3 设计正文第 14 节。
