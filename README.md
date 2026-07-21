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

确认、重建、取消和推进执行均使用 `/api/v1/instructions/{instruction_id}/...`。重建、取消请求体为：

```json
{"reason": "演示原因"}
```

推进执行请求体为：

```json
{"target_progress": "50"}
```

当 `DEMO_MODE=false` 时，模拟信号、固定场景、重置和执行推进接口返回 403。

## 测试

```powershell
uv run pytest
```

测试使用临时 SQLite，不修改本地演示数据库。

## 接口数据约定

- 金额、价格、权重和进度以十进制字符串返回。
- 时间以 Asia/Shanghai 的 ISO 8601 字符串返回，例如 `2026-07-21T09:31:00+08:00`。
- 指令列表和详情都返回 `allowed_actions`。
- `execution_progress` 和 `remaining_quantity` 由已持久化的明细实时计算，不作为冗余列保存。
- `generation_context` 是每个版本创建时的不可变账户数据快照。

