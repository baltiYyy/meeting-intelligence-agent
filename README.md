# 智能会议助手（Meeting Intelligence Agent）

面向团队会议的 AI Agent 项目，目标是从授权转写中生成带证据的纪要、行动项和决策，并通过飞书任务追踪与会前回顾延续会议成果。

**当前状态**　仓库提供可运行的离线评测与飞书接口 POC。Agent 工作流和任务同步服务处于设计阶段，真实模型效果及自动触发仍待验证。

## 核心功能设计

- **纪要与行动项**　从授权转写中独立生成纪要、行动候选和决策候选，引用原文证据。
- **飞书任务同步**　匹配已有任务，判断是否需要创建或更新，经批准后写入，按 GUID 回读并对账。
- **跨会议回顾**　汇总未完成任务和已确认决策，按用户权限展示来源与状态时点。

## 系统设计

[系统设计概览](docs/design_overview.md) · [详细架构（v0.3）](docs/architecture.md)

| 图纸 | 高清预览 | 可编辑源文件 |
| --- | --- | --- |
| 业务闭环 | [PNG](docs/diagrams/business_workflow.png) | [draw.io](docs/diagrams/business_workflow.drawio) |
| 系统架构 | [PNG](docs/diagrams/system_architecture.png) | [draw.io](docs/diagrams/system_architecture.drawio) |
| Agent 工作流 | [PNG](docs/diagrams/agent_workflow.png) | [draw.io](docs/diagrams/agent_workflow.drawio) |
| 任务状态机 | [PNG](docs/diagrams/task_state_machine.png) | [draw.io](docs/diagrams/task_state_machine.drawio) |

## 评测与接口验证

- **Benchmark**　40 场合成会议、364 个转写段、221 条纪要参考事实、95 条确定行动项、54 条边界案例。30 项单测全部通过，标注自检 0 错误。 [数据、标注与评分说明](docs/benchmark.md)
- **飞书 API POC**　已验证应用与机器人身份、妙记转写和录制下载、Task v2 创建及完成重开、指定视频会议实例详情、机器人主日历读取。测试用户日历与会议自动触发仍待验证。 [脱敏实测报告](docs/feishu_poc.md)

使用 Python 3.10 或更新版本，从仓库根目录运行离线检查。

```text
cd meeting_benchmark
python -m unittest discover -s evaluation
python evaluation/validate_annotations.py
```

## 项目结构

```text
docs/                    系统设计、评测说明与接口报告
└── diagrams/            四张架构图的 draw.io 源文件和 PNG
meeting_benchmark/
├── build_dataset.py     构建评测数据
├── datasets/            合成数据及参考标注
├── evaluation/          评测、标注自检与单测
├── poc/feishu/          飞书接口验证代码
└── source/              合成案例与复核记录
```

飞书 POC 凭证存放在本地 `.env`，采集的原始产物写入被 Git 忽略的目录。 [配置模板](meeting_benchmark/.env.example) · [POC 复现方式](docs/feishu_poc.md#本地复现)
