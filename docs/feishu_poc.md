# 飞书接口可行性验证

测试使用企业自建应用和获授权的模拟会议。报告记录接口状态及字段行为，凭证和原始产物保存在授权测试环境。

## 结果概览

| 接口或场景 | 实测结果 | 范围与限制 |
| --- | --- | --- |
| 应用身份认证 | 企业自建应用经 `client_credentials` 签发返回 HTTP `200`、业务码 `0`，有效期 `7200` 秒。对照环境出现过 `400 / 21001` 或 `invalid_scope`。 | 成功结果限于测试身份及其生效版本。对照环境的访问控制策略未核实。 |
| 妙记基本信息、AI 产物、TXT、SRT、媒体链接及录制 | 调整目标资源的组织内阅读、下载和导出权限前，五项元数据或导出请求均为 `403 / 2091005`。同一资源复测均返回 HTTP `200`，MP4 后续下载成功。 | Scope 与资源权限分别生效。成功文件流无 JSON 业务码。AI 产物样本包含 `summary`、`transcript`、`keywords`、`minute_chapters`，未包含 `minute_todos`。 |
| Task v2 | 应用可请求任务列表。创建一条测试任务并指定已核验负责人后，查详情、改截止时间、完成和重新打开均返回 `200 / 0`。 | 单条任务在同一应用下以 `guid` 回读。测试未覆盖重放去重、任意用户待办可见性、远端取消或并发变更。 |
| 视频会议详情及产物 | 指定会议实例的详情返回 `200 / 0`。妙记的 `generated_source.source_entity_id` 与返回的 `meeting.id` 一致。会议产物模式返回空对象。 | 会议号与实例 ID 分开。当前测试权限未覆盖产物字段，会议反查妙记、通过视频会议接口下载录制均待验证。 |
| 机器人及日历 | 新增 `calendar:calendar:read` 后，机器人能力启用前日历列表和搜索为 `404 / 190007`，机器人信息为 `200 / 11205`。发布机器人后，`activate_status=2`，可查询机器人主日历及其日程，对照时间窗为空。 | 未定位测试用户主日历，未调用该目标的日程列表。用户日历的资源角色、实际日程读取及日程到会议实例的映射继续待验证。 |
| 事件及自动接入 | 普通会议开始和结束事件、日程变更事件仅核对文档。 | 事件投递、会议自动触发、妙记自动发现及用户 OAuth 待验证。 |

## 妙记与证据时间轴

基本信息返回 `data.minute`，含标题、时长、所有者和来源类型等字段。SRT 含毫秒表示的起始和结束时间，TXT 含说话人显示标签与起点。样本 SRT 的 20 段字幕落在约 141 秒的 MP4 媒体时间轴内，支持用相对时间作粗定位。样本未观察到屏幕共享画面，也未发现逐段独立用户标识。毫秒表示精度不等同于对齐误差或 ASR 精度，漂移、多说话人及屏幕共享需另外测试。

转写可用于建立稳定的证据段。已核验的应用内 `open_id` 可用于身份映射，所有者与说话人身份仍需分别确认。 [行动项与证据设计](architecture.md#6-agent-工作流审核与恢复)

## Task v2 生命周期实测

创建时传入 `summary`、`members`、`due` 和 `client_token`，负责人使用测试应用范围中的 `open_id`。详情与更新通过同一 `task_guid` 路由。飞书界面任务编号是独立字段。

场景依次验证初始 `todo`、修改截止时间仍为 `todo`、设置非零 `completed_at` 后为 `done`、写回字符串 `"0"` 后回到 `todo`。截止和完成时间字段以 Unix 毫秒字符串提交，独立回读在本样本中表现为秒级。幂等窗口与重复请求行为仅核对文档。 [Task v2 说明](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/task-v2/overview)

## 权限与跨资源关联

- 妙记来源类型为 `meeting` 时，可用来源实体 ID 回读该会议实例并验证一致性。保留会议实例 ID、会议号、妙记 Token、任务 GUID、日历 ID 和日程 ID 的独立语义。
- 日历元数据、日程读取 Scope 与目标日历资源角色分别核验。应用能读取自己的主日历，只证明该资源在此身份下可读。目标用户日历仍需显式资源权限。
- 执行结果未知时按 GUID 回读和对账的处理属于候选设计，重放去重及恢复仍待验证。 [任务状态机与同步](architecture.md#7-任务状态机与同步)

[会议详情](https://open.feishu.cn/document/server-docs/vc-v1/meeting/get) · [日程列表](https://open.feishu.cn/document/server-docs/calendar-v4/calendar-event/list) · [架构 v0.3](architecture.md)

## 本地复现

从 `meeting_benchmark/` 运行。在本地创建 `.env` 并按照配置模板填写应用凭证及已获授权的测试资源。

```text
python -m poc.feishu --env-file .env
python -m poc.feishu.capture_minutes --env-file .env
```

第一条运行认证和只读探测，未配置资源时跳过相应接口。第二条在本地采集已授权妙记，产物位于忽略目录 `poc/test_data/`。Task v2 写入结果来自独立 POC 测试，本仓库的只读 CLI 不重放该场景。 [配置模板](../meeting_benchmark/.env.example)
