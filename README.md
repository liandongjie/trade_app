# 交易指令监控与操作台（后端 MVP）

本项目是仅用于需求讨论和业务演示的本地后端，不连接真实行情、生产数据库、券商、交易所或任何交易通道。

## 环境

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- SQLite

复制 `.env.example` 为本地 `.env` 可覆盖默认配置；不要提交 `.env`。默认数据库位于 `data/trade_demo.db`，服务只监听 `127.0.0.1`。

## 初始化与运行

```powershell
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

健康检查和 OpenAPI 文档：

- `http://127.0.0.1:8000/api/v1/health`
- `http://127.0.0.1:8000/docs`

## 演示流程

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/v1/demo/scenarios/fixed
Invoke-RestMethod http://127.0.0.1:8000/api/v1/dashboard/summary
Invoke-RestMethod http://127.0.0.1:8000/api/v1/instructions
```

确认、重建、取消和异常重试均使用 `/api/v1/instructions/{instruction_id}/...`。操作备注选填；有备注时请求体为：

```json
{"reason": "演示备注"}
```

无备注时可以不发送请求体，也可以发送 `{}`、JSON `null` 或 `{"reason": null}`。空字符串和纯空格会按无备注处理；非空备注会去除首尾空格，最长 500 字符。

PowerShell 示例：

```powershell
$instructionId = "INS-DEMO-ALPHA-1-A-V2"
$remarkBody = @{ reason = "核对完成，同意执行" } | ConvertTo-Json
Invoke-RestMethod -Method Post -ContentType "application/json" -Body $remarkBody "http://127.0.0.1:8000/api/v1/instructions/$instructionId/confirm"

# 无备注也可以直接调用
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/v1/instructions/$instructionId/confirm"
```

异常重试采用当前 MVP 临时规则 `ERROR → CONFIRMED`：保留已成交数量和金额，清除当前错误，并在 `RETRIED` 事件中保留原错误。由于本项目没有真实订单、在途订单和成交后持仓同步，已经部分成交的异常指令暂不允许直接重建，以避免重复交易。

推进执行请求体为：

```json
{"target_progress": "50"}
```

当 `DEMO_MODE=false` 时，模拟信号、固定场景、重置和执行推进接口返回 403。

### 确定性重新生成场景

`DEMO-REBUILD-001` 使用独立 Demo 状态表演示“部分成交后按最新信号重新生成”。先调用：

```text
POST /api/v1/demo/scenarios/DEMO-REBUILD-001/reset
```

再按顺序调用 `publish-v2`、`stop-and-cancel`、两次 `advance-cancellation`、
`refresh-account` 和 `rebuild`。`GET /api/v1/demo/scenarios/DEMO-REBUILD-001`
只读返回完整场景聚合。场景动作不会修改正式策略信号、交易指令或调用真实交易接口；
`DEMO_MODE=false` 时这些新路由不会注册，也不会出现在 OpenAPI 文档中。

场景中的四标的调整、T+1 剔除和资金不足结果是确定性 Demo 输出，不代表公司真实篮子生成算法。

`instruction_events` 是当前 MVP 的指令业务行为日志，只记录成功的业务状态变化。有备注时写入 `detail.reason`，无备注时省略该键。事件中的 `actor=demo_user` 只是本地演示值；生产系统必须从真实登录身份取得交易员操作人。本轮不扩展用户或权限体系，当前行为日志也尚未覆盖失败操作、IP、请求 ID 和权限拒绝等完整安全审计信息。

## 信号生命周期

策略信号具有 `UPDATING`（更新中）、`AVAILABLE`（成功可用）和 `FAILED`（更新失败）三种状态。只有 `AVAILABLE` 信号可被最新成功信号查询选中；新的更新中或失败记录不会覆盖上一条成功信号。

当前可按策略查询最新成功可用信号：

```text
GET /api/v1/signals/latest-available?strategy_id=<strategy_id>
```

`GET /api/v1/signals` 按 `signal_time`、`created_at`、`id` 依次降序返回。前端按 `strategy_id` 分组后，可以将每组第一条视为该策略业务时间最新的信号记录；当前最新成功可用信号仍必须以上述 `latest-available` 专用接口结果为准。

该接口只读，不会自动生成篮子，也不会自动回退并交易。当前最新可用信号按 `strategy_id` 查询；`sub_strategy` 维度仍待业务确认。直接创建 `AVAILABLE` 信号仅用于当前 Demo 和历史兼容路径；未来真实 PM 信号接入必须采用 `UPDATING → AVAILABLE/FAILED` 生命周期。本阶段尚未接入真实 PM 信号源。

## 测试

```powershell
uv run pytest
```

测试使用临时 SQLite，不修改本地演示数据库。

## 接口数据约定

- 金额、价格、权重和进度以十进制字符串返回。
- 时间以 Asia/Shanghai 的 ISO 8601 字符串返回，例如 `2026-07-21T09:31:00+08:00`。
- 应用层按 UTC 持久化业务时间，`updated_at` 仅在成功的业务写操作后更新。
- 指令列表和详情都返回 `allowed_actions`。
- `execution_progress`、买卖数量进度、买卖换手和 `remaining_quantity` 由已持久化数据实时计算，不作为冗余列保存。
- `generation_context` 是每个版本创建时的不可变账户数据快照。
