# 交易指令监控与操作台

面向交易员和基金经理的交易指令管理项目，覆盖策略信号、账户策略配置、指令生成与重建、状态流转、审计记录和权限控制。项目使用演示账号与模拟业务数据，不接入真实行情、券商、交易所或资金账户。

## 技术栈

- 后端：FastAPI、SQLAlchemy、Alembic
- 数据库：PostgreSQL；本地开发可使用 SQLite
- 缓存与并发控制：Redis
- 前端：Vue 3、TypeScript、Vite、Element Plus
- 部署：Docker Compose、Nginx；仓库包含 Render 部署配置

## 主要流程

```text
策略信号
  ↓
账户策略配置
  ↓
生成交易指令
  ↓
交易员确认 / 取消 / 重试
  ↓
出现新信号或账户状态变化
  ↓
停止旧指令 → 撤单 → 刷新账户 → 重新生成
  ↓
保留版本关系、生成记录和操作审计
```

指令重建会读取当前可用信号、最新账户策略配置和账户快照，旧版本保留原始生成上下文，新版本通过 `rebuild_from_id` / `replaced_by_id` 与前序版本关联。

## 权限与审计

系统提供 `PM` 和 `TRADER` 两类演示角色：

- `PM`：维护账户策略配置、操作演示信号；
- `TRADER`：确认、重建、取消和重试交易指令。

登录后使用 access token 访问受保护接口；refresh token 通过 httpOnly cookie 续期。写操作使用 `X-Request-ID` 关联 HTTP 请求、生成记录和指令事件，并对指令重建进行幂等保护。

演示账号：

```text
demo_pm      / demo-pm-pass
demo_trader  / demo-trader-pass
```

这些账号仅用于本地和演示环境。

## 本地运行

### Docker Compose

推荐使用 Docker Compose 同时启动 PostgreSQL、Redis、API 和前端：

```powershell
docker compose up --build -d
docker compose ps
```

默认访问：

- 前端：`http://localhost:8080`
- API：`http://localhost:8000`
- 健康检查：`http://localhost:8000/api/v1/health`
- OpenAPI：`http://localhost:8000/docs`

### 直接运行后端

```powershell
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

复制 `.env.example` 为 `.env` 可覆盖本地配置；不要提交 `.env`。

## 指令接口

```text
GET  /api/v1/dashboard/summary
GET  /api/v1/strategies
GET  /api/v1/accounts
GET  /api/v1/signals
GET  /api/v1/signals/latest-available
GET  /api/v1/instructions
GET  /api/v1/instructions/{instruction_id}
POST /api/v1/instructions/{instruction_id}/confirm
POST /api/v1/instructions/{instruction_id}/rebuild
POST /api/v1/instructions/{instruction_id}/cancel
POST /api/v1/instructions/{instruction_id}/retry
GET  /api/v1/account-strategy-configs
PUT  /api/v1/account-strategy-configs/{account_id}/{strategy_id}
GET  /api/v1/account-strategy-configs/{config_id}/events
```

指令列表使用 cursor/limit 分页；详情返回版本关系、执行进度、事件记录和对应的生成记录。

## 演示重建流程

`DEMO-REBUILD-001` 用于复现“旧指令执行期间收到新信号后重新生成”的完整过程：

```text
初始化场景
→ 发布 V2 信号
→ 停止旧指令并发起撤单
→ 推进撤单状态
→ 刷新账户快照
→ 使用最新信号和配置重新生成
```

该流程调用与正式指令重建相同的核心服务逻辑，但数据均为模拟数据。`DEMO_MODE=false` 时演示控制接口不会注册。

当前异常重试规则为 `ERROR → CONFIRMED`：保留已成交数量和金额，清除当前错误，并在 `RETRIED` 事件中记录原错误。由于项目未接入真实订单、在途委托和成交后持仓同步，已部分成交的异常指令不允许直接重建，以避免重复交易。

## 数据约定

- 金额、价格、权重和进度通过十进制字符串传输；
- 业务时间按 UTC 持久化，对外按 `Asia/Shanghai` 输出；
- `generation_context` 保存指令生成时的账户数据快照；
- `allowed_actions` 由当前状态计算，不在前端硬编码；
- 指令事件记录业务状态变化，生成记录保存 request ID、配置版本、输入信号和生成结果。

## 测试

```powershell
uv run pytest
cd frontend
npm run type-check
npm run build
```

PostgreSQL 集成测试通过 `POSTGRES_TEST_URL` 指向独立测试库；Redis 锁测试覆盖锁所有权与过期后释放场景。

## 项目边界

仓库中的行情、信号、账户、指令和成交数据均为模拟数据。项目没有接入真实交易通道，也不代表任何公司的生产交易规则或内部实现。
