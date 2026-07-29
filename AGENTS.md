# AGENTS.md

`trade_app` 的编码代理指南。目标是让 Codex 按任务定向读取代码，而不是每次通读仓库。

优先级：**用户本轮要求 > 实际代码/迁移 > 本文件**。发现不一致时先报告，不要静默按旧规则修改。

本文件应放在仓库根目录，默认作用于整个仓库；未来如在子目录增加更具体的 `AGENTS.md`，以距离被修改文件最近的说明为准。

## 1. 项目定位与边界

面向交易员的交易指令监控与操作台 MVP：

```text
策略目标权重/策略更新时间
→ 匹配基金产品交易账户
→ 结合资产、持仓、现金预留和约束生成账户级篮子指令
→ 交易员确认/重建/取消/异常重试
→ 模拟执行
→ 展示买卖进度、状态、版本链和行为日志
```

当前只用于本地演示，不连接真实行情、生产库、券商、交易所、真实订单/成交/持仓或真实权限系统。不要把 MVP 规则表述为生产最终规则。

## 2. 技术栈

- 后端：Python 3.13+、FastAPI、SQLAlchemy 2、Alembic、Pydantic Settings、SQLite、pytest、uv。
- 前端：Vue 3、TypeScript、Vite、Element Plus、Composition API、原生 `fetch`。
- 当前没有 Router、Pinia、Axios、Tailwind、WebSocket 或前端测试框架；没有明确必要时不要引入。

## 3. 按任务最小化读取

### 页面/筛选/样式

```text
frontend/src/views/InstructionConsole.vue
frontend/src/components/InstructionGroups.vue
frontend/src/components/InstructionFilters.vue
frontend/src/components/InstructionDetailDrawer.vue
frontend/src/styles.css
frontend/src/types/trade.ts
frontend/src/api/{client,trade}.ts
```

### 状态和交易员操作

```text
app/domain/state_machine.py
app/services/instruction_service.py
app/api/{routes,serializers}.py
app/schemas/requests.py
tests/test_{state_and_execution,actions_and_progress}.py
frontend/src/utils/status.ts
```

### 金额/换手/进度

```text
app/domain/calculation.py
app/api/serializers.py
app/services/instruction_service.py
tests/test_{calculation,actions_and_progress}.py
frontend/src/utils/format.ts
```

### 模型/迁移

```text
app/models/entities.py
migrations/versions/
app/api/serializers.py
frontend/src/types/trade.ts
tests/test_migrations.py
```

### Demo 数据

```text
app/services/demo_service.py
app/services/instruction_service.py
tests/test_{demo_and_queries,generation_and_rebuild}.py
```

### 启动/环境

```text
README.md
pyproject.toml
app/{config,database,main}.py
app/utils/time.py
alembic.ini
frontend/{package.json,vite.config.ts}
```

只有不足以定位问题时才扩大阅读范围。

## 4. 业务术语

- **Strategy**：策略；一个策略可绑定多个账户，同一账户也可绑定多个策略。
- **StrategySignal**：策略目标权重快照。字段仍为 `signal_time`，页面文案为“策略更新时间”。
- **Fund Product**：基金产品；当前通过账户上的 `product_id/product_name` 内联表示，无独立产品表。
- **TradeAccount**：基金产品下的具体交易账户；不要再把产品和账户视为同一概念。
- **TradeInstruction**：某个策略信号针对某交易账户生成的账户级篮子指令。
- **TradeInstructionItem**：单只证券的买卖方向、计划/已执行数量和金额。
- **InstructionEvent**：成功业务状态变化的行为日志，不是完整安全审计。
- **generation_context**：创建该版本时的资产、现金、持仓、约束不可变快照。

当前 `actor=demo_user` 只是演示值；生产必须来自真实登录交易员。行为日志暂不覆盖失败操作、IP、请求 ID 和权限拒绝。

## 5. 核心关系和约束

```text
Strategy 1─N StrategySignal
Strategy N─N TradeAccount（StrategyAccountBinding）
StrategySignal 1─N TradeInstruction
TradeAccount 1─N TradeInstruction
TradeInstruction 1─N Item / Event
TradeInstruction 1─0..1 后续重建版本
```

数据库约束：

- 策略和账户绑定唯一；
- `signal_id + account_id + version` 唯一；
- `rebuild_from_id` 唯一，同一旧版本最多重建一次；
- 新旧版本用 `rebuild_from_id/replaced_by_id` 双向关联；
- SQLite 必须启用外键。

同一账户可跑多个策略；当前不做跨策略合并、净额或冲突消除。

## 6. 状态机

唯一来源：`app/domain/state_machine.py`。Service 校验、序列化 `allowed_actions`、前端按钮必须复用同一规则。

| 状态 | 当前允许操作 |
|---|---|
| `PENDING_CONFIRM` | confirm、rebuild、cancel、detail |
| `CONFIRMED` | rebuild、cancel、advance_execution、detail |
| `EXECUTING` | cancel、advance_execution、detail |
| `ERROR` 且零成交 | retry、rebuild、detail |
| `ERROR` 且已有成交 | retry、detail |
| 其他终态 | detail |

`advance_execution` 仅为 Demo 能力，不能显示在交易员正式操作列。

**待业务确认**：“除执行中外，其他状态是否均允许重建”。未明确前不要放宽当前状态机。

## 7. 必须保持的业务不变量

### 重建

- 必须创建新 ID 和递增版本，禁止覆盖旧版本金额、明细和快照；
- 旧指令变 `REPLACED`，双向关联新版本；
- 新旧版本分别记录行为日志；
- 整个过程在同一事务完成。

### 成交不可回退

- 取消只停止剩余部分；
- 不得减少 `executed_quantity/executed_amount`；
- 买卖进度只用于监控，不会“退钱”或撤销既有成交。

### 部分成交 ERROR

当前没有真实订单、在途订单和成交后持仓同步。若任一明细已有成交，直接重建必须返回 409：

```text
code=PARTIAL_EXECUTION_REBUILD_UNSUPPORTED
```

且状态、明细、版本、事件、`updated_at` 均不变化。

### Retry

临时 MVP 规则：`ERROR → CONFIRMED`。保留成交，清除当前错误，在 `RETRIED` 日志中保留原错误并更新 `updated_at`。

### 快照

创建指令时深拷贝账户数据；后续账户变化不得污染历史 `generation_context`。

### 金额与时间

- 后端业务计算只用 `Decimal`，禁止 `float`；API 金额/价格/权重/进度返回字符串。
- 时间通过 `app/utils/time.py`；UTC 持久化，Asia/Shanghai 输出 `+08:00` ISO 8601。
- `updated_at` 只在成功写操作后更新；查询、422、409、回滚不更新。
- 同一次操作尽量只取一次业务时间供状态、事件和版本共用。

### 操作备注

confirm/rebuild/cancel/retry 的 `reason` 选填：

- 无请求体、`null`、`{}`、`{"reason":null}` 均允许；
- 空串/纯空格转 `None`；有内容时 trim；最长 500；
- 无备注时行为日志省略 `detail.reason`；取消无备注时 `cancel_reason=None`。

## 8. 计算口径

定义在 `app/domain/calculation.py`，前端只展示后端结果。

```text
target_market_value = total_assets × (1 - cash_reserve_ratio)
buy_turnover  = planned_buy_amount  / target_market_value × 100%
sell_turnover = planned_sell_amount / target_market_value × 100%
买进度 = BUY 已执行数量合计 / BUY 计划数量合计 × 100%
卖进度 = SELL 已执行数量合计 / SELL 计划数量合计 × 100%
```

规则：

- 目标市值 `<=0` 时换手为 `null`；有效目标下零金额为 `"0.00"`；
- 无某方向计划时该方向进度为 `null`，前端显示 `—`，不是 `0%`；
- 有计划但零成交为 `"0.00"`；进度限制在 0–100；
- 原金额口径 `execution_progress` 保留以兼容接口；
- Demo 按 A 股 100 股整手向下取整，推进至 100% 时补齐计划数量。

## 9. 后端职责

| 路径 | 职责 |
|---|---|
| `app/main.py` | 创建应用、异常处理、挂载路由 |
| `app/config.py` | APP_ENV、DEMO_MODE、DATABASE_URL、BUSINESS_TIMEZONE |
| `app/database.py` | Engine/Session、SQLite 外键 |
| `app/models/entities.py` | ORM 与数据库约束 |
| `app/domain/state_machine.py` | 状态、事件、动作和允许操作 |
| `app/domain/calculation.py` | Decimal、整手、篮子、换手、进度 |
| `app/services/instruction_service.py` | 生成、确认、重建、取消、重试、模拟执行、日志 |
| `app/services/query_service.py` | 列表、详情、统计、版本链 |
| `app/services/demo_service.py` | 固定场景、重置、模拟信号 |
| `app/api/routes.py` | HTTP 参数、Session 事务边界；不放核心计算 |
| `app/api/serializers.py` | Decimal、时区、派生字段、allowed_actions |
| `app/schemas/requests.py` | 请求校验和规范化 |

## 10. 前端职责

| 路径 | 职责 |
|---|---|
| `views/InstructionConsole.vue` | 页面状态、刷新、详情、操作弹窗、请求竞态 |
| `components/InstructionFilters.vue` | 常用/高级筛选、账户本地模糊搜索 |
| `components/InstructionGroups.vue` | 策略→信号分组、主表、按钮 |
| `components/InstructionDetailDrawer.vue` | 概要、明细、生成依据、行为日志、版本链 |
| `api/client.ts` | GET/POST 和统一错误解析 |
| `api/trade.ts` | 固定业务 API 函数 |
| `types/trade.ts` | 后端响应类型；开放 JSON 外不要使用 `any` |
| `utils/format.ts` | 展示格式，不承担业务计算 |
| `utils/status.ts` | 状态/事件/方向中文映射唯一来源 |

账户下拉可按产品名/ID、账户名/ID模糊查找，但选中后只向 `/instructions` 发送精确 `account_id`，不能发送模糊关键词或对结果做假筛选。

## 11. 当前页面约定

主表：

```text
产品/交易账户 | 指令ID | 创建时间 | 目标市值 | 买/卖金额 | 买/卖换手
| Diff | 操作 | 状态 | 买/卖进度 | 更新时间 | 详情
```

- 主表不显示版本；版本保留在详情和版本链；
- `generated_at` 页面文案为“创建时间”；
- 1366×768、100% 缩放下不得横向溢出；禁止用裁剪或隐藏滚动条伪造。

筛选：

- 常用：策略、交易账户、状态；
- 高级：指令 ID、开始/结束时间、显示历史版本；
- 折叠不清空条件，重置必须清除全部条件。

操作弹窗：二次确认、备注选填、提交防重复；成功刷新统计/列表/当前详情；失败保留弹窗和备注；一次点击只能产生一笔写请求。

## 12. API 索引

统一前缀 `/api/v1`。

查询：

```text
GET /health
GET /dashboard/summary
GET /strategies
GET /accounts
GET /signals
GET /instructions
GET /instructions/{instruction_id}
```

`GET /instructions` 参数：`strategy_id/account_id/status/start_time/end_time/instruction_id/include_history`；时间必须带时区。

交易员操作：

```text
POST /instructions/{id}/confirm
POST /instructions/{id}/rebuild
POST /instructions/{id}/cancel
POST /instructions/{id}/retry
```

Demo：

```text
POST /instructions/{id}/advance-execution
POST /demo/signals
POST /demo/reset
POST /demo/scenarios/fixed
```

`DEMO_MODE=false` 时必须拒绝 Demo 接口。

业务错误格式：

```json
{"code":"...","message":"...","current_status":"..."}
```

422 使用 FastAPI `detail[]`。

## 13. 运行与验证

后端：

```powershell
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
uv run pytest
```

固定场景：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/v1/demo/scenarios/fixed
```

前端：

```powershell
cd frontend
npm install
npm run dev
npm run type-check
npm run build
```

Vite 将 `/api` 代理到 `127.0.0.1:8000`；不要为了本地开发随意修改 CORS。

Git 检查：

```powershell
git status --short
git diff --check
git diff --stat
git ls-files --others --exclude-standard
```

后端改动至少跑 pytest；迁移改动再跑 Alembic；前端改动必须跑 type-check/build；联动改动运行全部并做浏览器联调。

## 14. 测试定位

| 文件 | 重点 |
|---|---|
| `test_calculation.py` | Decimal、整手、换手、方向进度 |
| `test_generation_and_rebuild.py` | 绑定、生成、快照、版本、多策略账户 |
| `test_state_and_execution.py` | 状态流转、取消、执行、不可回退 |
| `test_actions_and_progress.py` | retry、ERROR 边界、备注、日志、updated_at |
| `test_demo_and_queries.py` | 固定场景、筛选、统计、历史、时区 |
| `test_migrations.py` | 旧库升级和空库 upgrade head |

修改规则时更新对应测试，不要只规避旧断言。

## 15. 迁移规则

- 不修改已提交迁移；新增 Alembic revision；
- SQLite 收紧非空使用 batch：先加可空、回填、再收紧；
- 同时验证已有数据库逐步升级和空库直接 `upgrade head`；
- 不用 `Base.metadata.create_all()` 代替正式迁移验证。

## 16. Bug 排查

1. 记录分支/HEAD、请求方法/URL/体、状态码、错误码、`instruction_id`、页面筛选。
2. 先看 API 原始响应，再判断层级：

```text
展示错 → 前端类型/格式/组件
响应错 → serializer/query/service
按钮错 → state_machine + allowed_actions + 前端过滤
金额/进度错 → calculation + items
脏状态 → 事务前校验 + event + updated_at + version
```

3. 优先重载固定场景排除本地历史数据。
4. 失败的 409/422 后验证状态、明细、事件、版本、`updated_at` 均无变化。
5. 最小修复根因，不顺手重构、升级依赖或扩展业务。

## 17. Git 与安全

开始任务：

```powershell
git status --short
git branch --show-current
git log --oneline --decorate -5
```

- 从最新 `main` 创建 `feat/fix/refactor/trade-instruction-*` 分支；
- 未经用户明确要求，不 commit/push/merge；
- 一次提交一个主题，优先明确文件列表，不无条件 `git add .`；
- 线性关系优先 `git merge --ff-only`；
- 未经许可禁止 force push、reset --hard、rebase、amend、删除分支或覆盖历史。

不得提交：

```text
.env .venv/ data/ *.db *.sqlite *.sqlite3 .vscode/
frontend/node_modules/ frontend/dist/ __pycache__/ .pytest_cache/
```

`.env.example` 可提交，但不能含真实密钥或生产地址；不要读取并输出本地 `.env` 内容。

## 18. 默认禁止范围

除非用户明确要求，不要：

- 接入真实券商/交易所/生产系统或自动下单；
- 增加订单、成交、持仓账本或跨策略净额；
- 放宽待确认的状态机；
- 建设完整权限、安全审计、MQ、Redis、Celery、WebSocket 或微服务；
- 把 Demo 操作混入正式操作；
- 前端重新计算后端业务指标；
- 使用 float 处理金额；
- 为未来假设提前设计复杂抽象。

## 19. 已知基线警告

可能出现：Starlette/httpx 弃用、Alembic `path_separator`、Vite 主 chunk >500 kB、Windows LF/CRLF。若内容与基线一致可记录后继续；类型、数量或含义变化时必须调查。

## 20. 完成报告

至少给出：分支/HEAD、变更和原因、文件、业务/API/迁移变化、实际测试命令与数量、前端构建、HTTP/浏览器联调、Git diff、未完成、人工验证、风险、commit/push/merge 状态、服务是否停止。

不要只写“测试通过”。

## 21. 维护本文件

状态机、账户语义、API、公式、模型/迁移、命令、Git 安全边界或外部系统接入变化时同步更新。只写已确认规则；讨论中的内容标记“待业务确认”。
