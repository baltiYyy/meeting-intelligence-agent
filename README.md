# 智能会议助手（Meeting Intelligence Agent）

基于 AI Agent 的智能会议助手，实现会议纪要生成、行动项抽取、飞书任务同步及跨会议决策知识管理。

## 项目进度

当前已完成离线评测体系、飞书接口可行性验证和三版架构设计。正式 Agent 实现、真实模型评测和自动化联动仍在规划中。

| 内容 | 入口 |
| --- | --- |
| 离线评测 | [数据结构、标注与评测说明](meeting_benchmark/README.md)。包含 40 场合成会议、364 个转写段、221 条纪要参考事实、95 条确定行动项和 54 条边界案例。 |
| 飞书接口 POC | [脱敏实测报告](meeting_benchmark/reports/feishu_api_poc.md)和[复现代码](meeting_benchmark/poc/feishu/)。涵盖应用认证、妙记、Task v2、视频会议与日历的测试结果及限制。 |
| 架构评审 | [三版架构索引](docs/architecture/README.md)和 [v0.3 导师评审摘要](docs/architecture/v0.3/mentor_review.md)。每版包含四张可用 diagrams.net 打开的可编辑图。 |

## 运行离线自检

从仓库根目录运行，使用 Python 3.10 或更新版本及标准库。

```text
cd meeting_benchmark
python -m unittest discover -s evaluation
python evaluation/validate_annotations.py
```

评测数据均为合成内容，发言、人物与业务场景用于测试。飞书 POC 的凭证通过本地 `.env` 提供，原始响应与录制只保存在被 Git 忽略的目录。 [本地配置模板](meeting_benchmark/.env.example) · [POC 复现方式](meeting_benchmark/reports/feishu_api_poc.md#本地复现)
