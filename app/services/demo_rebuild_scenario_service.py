from datetime import UTC, datetime

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.domain.calculation import as_decimal
from app.domain.demo_scenario import DemoRebuildReason, DemoScenarioStep
from app.domain.state_machine import InstructionStatus
from app.models import (
    AccountStrategyConfig,
    AccountStrategyConfigEvent,
    BasketGenerationAttempt,
    DemoScenarioState,
    InstructionEvent,
    Strategy,
    StrategyAccountBinding,
    StrategySignal,
    TradeAccount,
    TradeInstruction,
    TradeInstructionItem,
)
from app.services.config_service import latest_config
from app.services.errors import BusinessError
from app.services.instruction_service import (
    generate_instructions_for_signal,
    rebuild_instruction,
)
from app.utils.time import business_timezone, ensure_utc, to_business_iso, utc_now


SCENARIO_ID = "DEMO-REBUILD-001"
TIMEZONE = "Asia/Shanghai"

# 真实链路数据（与固定场景隔离，前缀 REAL）
REAL_STRATEGY_ID = "STRAT-DEMO-REAL"
REAL_ACCOUNT_ID = "ACC-DEMO-REAL"
REAL_V1_SIGNAL_ID = "SIG-DEMO-REAL-V1"
REAL_V2_SIGNAL_ID = "SIG-DEMO-REAL-V2"
REAL_V1_INSTRUCTION_ID = "INS-DEMO-REAL-V1"
REAL_V2_INSTRUCTION_ID = "INS-DEMO-REAL-V2"
REAL_V1_ATTEMPT_ID = "ATT-DEMO-AUTO-V1"
REAL_V2_ATTEMPT_ID = "ATT-DEMO-REBUILD-V2"

# 账户确定性持仓种子：与场景故事一致，驱动真实生成/重建计算。
REAL_HOLDINGS = [
    {"symbol": "SIM001.SZ", "symbol_name": "模拟标的1", "quantity": 150000, "price": "10.00", "market_value": "1500000.00", "sellable_quantity": 150000},
    {"symbol": "SIM002.SZ", "symbol_name": "模拟标的2", "quantity": 75000, "price": "20.00", "market_value": "1500000.00", "sellable_quantity": 75000},
    {"symbol": "SIM003.SZ", "symbol_name": "模拟标的3", "quantity": 60000, "price": "25.00", "market_value": "1500000.00", "sellable_quantity": 60000},
    {"symbol": "SIM004.SZ", "symbol_name": "模拟标的4", "quantity": 30000, "price": "50.00", "market_value": "1500000.00", "sellable_quantity": 30000},
]
def _time(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 7, 30, hour - 8, minute, second, tzinfo=UTC)


STEP_TIMES = {
    DemoScenarioStep.V1_BASKET_EXECUTING: _time(10, 14, 30),
    DemoScenarioStep.V2_AVAILABLE: _time(10, 15, 2),
    DemoScenarioStep.CANCELLATION_REQUESTED: _time(10, 15, 30),
    DemoScenarioStep.CANCELLATION_PARTIAL: _time(10, 16, 0),
    DemoScenarioStep.CANCELLATION_COMPLETED: _time(10, 16, 45),
    DemoScenarioStep.ACCOUNT_REFRESHED: _time(10, 17, 5),
    DemoScenarioStep.REBUILD_SUCCEEDED: _time(10, 17, 21),
}

STEP_ORDER = {step: index for index, step in enumerate(DemoScenarioStep)}

BLOCKING_MESSAGES = {
    "NO_AVAILABLE_SIGNAL": "当前没有成功可用信号",
    "BASKET_NOT_STOPPED": "当前篮子尚未停止提交",
    "ACTIVE_REPORTED_ORDERS": "当前仍有活动委托",
    "PENDING_CANCEL_ORDERS": "当前仍有待撤委托",
    "ACCOUNT_SNAPSHOT_MISSING": "当前没有可用的账户快照",
    "ACCOUNT_SNAPSHOT_STALE": "账户资金或持仓数据已超过120秒",
    "CONFIG_INVALID": "当前配置快照无效",
    "GENERATOR_UNAVAILABLE": "篮子生成服务当前不可用",
    "GENERATION_IN_PROGRESS": "当前已有生成中的任务",
    "SCENARIO_REBUILD_COMPLETED": "本场景已完成重新生成，如需再次演示请先重置场景",
}

V1_WEIGHTS = [
    {"symbol": "SIM001.SZ", "symbol_name": "模拟标的1", "target_weight": "0.250", "reference_price": "10.00"},
    {"symbol": "SIM002.SZ", "symbol_name": "模拟标的2", "target_weight": "0.250", "reference_price": "20.00"},
    {"symbol": "SIM003.SZ", "symbol_name": "模拟标的3", "target_weight": "0.250", "reference_price": "25.00"},
    {"symbol": "SIM004.SZ", "symbol_name": "模拟标的4", "target_weight": "0.250", "reference_price": "50.00"},
]

V2_WEIGHTS = [
    {"symbol": "SIM001.SZ", "symbol_name": "模拟标的1", "target_weight": "0.100", "reference_price": "10.00"},
    {"symbol": "SIM002.SZ", "symbol_name": "模拟标的2", "target_weight": "0.100", "reference_price": "20.00"},
    {"symbol": "SIM003.SZ", "symbol_name": "模拟标的3", "target_weight": "0.100", "reference_price": "25.00"},
    {"symbol": "SIM004.SZ", "symbol_name": "模拟标的4", "target_weight": "0.700", "reference_price": "50.00"},
]


def _demo_id_factory(_signal_id: str, _account_id: str, version: int) -> str:
    return f"INS-DEMO-REAL-V{version}"


def _demo_attempt_id_factory(attempt_id: str):
    """固定尝试 ID，保证两次重置输出完全一致。"""

    def factory(_signal_id: str, _account_id: str, _version: int) -> str:
        return attempt_id

    return factory
class DemoRebuildNotReady(BusinessError):
    def __init__(self, blocking_reasons: list[dict]):
        super().__init__(
            "DEMO_REBUILD_NOT_READY",
            "当前场景尚不满足重新生成条件",
            http_status=409,
        )
        self.blocking_reasons = blocking_reasons


class _VersionConflict(Exception):
    def __init__(self, current: DemoScenarioState):
        self.current = current


def _not_found() -> BusinessError:
    return BusinessError(
        "DEMO_SCENARIO_NOT_FOUND", "Demo场景不存在", http_status=404
    )


def _invalid_transition(state: DemoScenarioState, action: str) -> BusinessError:
    return BusinessError(
        "INVALID_DEMO_SCENARIO_TRANSITION",
        f"场景步骤 {state.current_step.value} 不允许操作 {action}",
        http_status=409,
        current_status=state.current_step.value,
    )


def _request_conflict(message: str) -> BusinessError:
    return BusinessError("DEMO_REQUEST_ID_CONFLICT", message, http_status=409)


def _get_state(session: Session, scenario_id: str) -> DemoScenarioState:
    if scenario_id != SCENARIO_ID:
        raise _not_found()
    state = session.scalar(
        select(DemoScenarioState).where(DemoScenarioState.scenario_id == scenario_id)
    )
    if state is None:
        raise _not_found()
    return state


def _atomic_update(
    session: Session,
    state: DemoScenarioState,
    *,
    step: DemoScenarioStep,
    scenario_time: datetime,
    scenario_version: int,
    **values,
) -> DemoScenarioState:
    result = session.execute(
        update(DemoScenarioState)
        .where(
            DemoScenarioState.scenario_id == state.scenario_id,
            DemoScenarioState.scenario_version == state.scenario_version,
            DemoScenarioState.row_revision == state.row_revision,
        )
        .values(
            current_step=step,
            scenario_time=ensure_utc(scenario_time),
            scenario_version=scenario_version,
            row_revision=state.row_revision + 1,
            updated_at=utc_now(),
            **values,
        )
    )
    session.expire_all()
    current = _get_state(session, state.scenario_id)
    if result.rowcount != 1:
        raise _VersionConflict(current)
    return current


# ---------- 真实链路：确定性种子 ----------


def _cleanup_real_rows(session: Session) -> None:
    real_ids = [REAL_V1_INSTRUCTION_ID, REAL_V2_INSTRUCTION_ID]
    signal_ids = [REAL_V1_SIGNAL_ID, REAL_V2_SIGNAL_ID]
    config = latest_config(session, REAL_ACCOUNT_ID, REAL_STRATEGY_ID)
    if config is not None:
        session.execute(
            delete(AccountStrategyConfigEvent).where(
                AccountStrategyConfigEvent.config_id == config.id
            )
        )
        session.execute(delete(AccountStrategyConfig).where(AccountStrategyConfig.id == config.id))
    session.execute(
        delete(BasketGenerationAttempt).where(
            BasketGenerationAttempt.signal_id.in_(signal_ids)
        )
    )
    session.execute(
        delete(TradeInstructionItem).where(
            TradeInstructionItem.instruction_id.in_(real_ids)
        )
    )
    session.execute(
        delete(InstructionEvent).where(
            InstructionEvent.instruction_id.in_(real_ids)
        )
    )
    session.execute(
        delete(TradeInstruction).where(TradeInstruction.instruction_id.in_(real_ids))
    )
    session.execute(
        delete(StrategySignal).where(StrategySignal.id.in_(signal_ids))
    )
    session.execute(
        delete(StrategyAccountBinding).where(
            StrategyAccountBinding.strategy_id == REAL_STRATEGY_ID
        )
    )
    session.execute(delete(TradeAccount).where(TradeAccount.id == REAL_ACCOUNT_ID))
    session.execute(delete(Strategy).where(Strategy.id == REAL_STRATEGY_ID))
def _ensure_real_seed(session: Session) -> None:
    """幂等创建真实链路行：策略/账户/绑定/V1信号/V1篮子/配置。"""
    strategy = session.get(Strategy, REAL_STRATEGY_ID)
    if strategy is None:
        strategy = Strategy(
            id=REAL_STRATEGY_ID,
            name="四标的权重演示策略",
            enabled=True,
            created_at=_time(9, 0),
        )
        session.add(strategy)
    account = session.get(TradeAccount, REAL_ACCOUNT_ID)
    if account is None:
        account = TradeAccount(
            id=REAL_ACCOUNT_ID,
            name="演示产品-交易账户",
            product_id="DEMO_PRODUCT_STOCK_BROKER",
            product_name="演示产品",
            total_assets=Decimal("10000000"),
            cash_reserve_ratio=Decimal("0.05"),
            holdings_snapshot=REAL_HOLDINGS,
            constraints_snapshot={},
            enabled=True,
            created_at=_time(9, 0),
        )
        session.add(account)
    binding = session.scalar(
        select(StrategyAccountBinding).where(
            StrategyAccountBinding.strategy_id == REAL_STRATEGY_ID,
            StrategyAccountBinding.account_id == REAL_ACCOUNT_ID,
        )
    )
    if binding is None:
        session.add(
            StrategyAccountBinding(
                strategy_id=REAL_STRATEGY_ID,
                account_id=REAL_ACCOUNT_ID,
                enabled=True,
                created_at=_time(9, 0),
            )
        )
    config = latest_config(session, REAL_ACCOUNT_ID, REAL_STRATEGY_ID)
    if config is None:
        config = AccountStrategyConfig(
            account_id=REAL_ACCOUNT_ID,
            strategy_id=REAL_STRATEGY_ID,
            version=1,
            config_snapshot={"cash_reserve_ratio": "0.05"},
            enabled=True,
            created_by="demo_pm",
            updated_by="demo_pm",
            created_at=_time(9, 15),
            updated_at=_time(9, 15),
        )
        session.add(config)
        session.flush()
        session.add(
            AccountStrategyConfigEvent(
                config_id=config.id,
                action="CREATED",
                version=config.version,
                actor="demo_pm",
                detail={"config_snapshot": config.config_snapshot},
                created_at=_time(9, 15),
            )
        )
    signal_v1 = session.get(StrategySignal, REAL_V1_SIGNAL_ID)
    if signal_v1 is None:
        signal_v1 = StrategySignal(
            id=REAL_V1_SIGNAL_ID,
            strategy_id=REAL_STRATEGY_ID,
            signal_time=_time(9, 20),
            weights_snapshot=V1_WEIGHTS,
            status="AVAILABLE",
            error_message=None,
            available_at=_time(9, 20),
            created_at=_time(9, 20),
            updated_at=_time(9, 20),
        )
        session.add(signal_v1)
        session.flush()
    if session.get(TradeInstruction, REAL_V1_INSTRUCTION_ID) is None:
        generate_instructions_for_signal(
            session,
            signal_v1,
            actor="demo_system",
            generated_at=_time(9, 20, 2),
            id_factory=_demo_id_factory,
            attempt_id_factory=_demo_attempt_id_factory(REAL_V1_ATTEMPT_ID),
        )
def _ensure_real_signal_v2(session: Session) -> None:
    if session.get(StrategySignal, REAL_V2_SIGNAL_ID) is not None:
        return
    session.add(
        StrategySignal(
            id=REAL_V2_SIGNAL_ID,
            strategy_id=REAL_STRATEGY_ID,
            signal_time=_time(10, 15),
            weights_snapshot=V2_WEIGHTS,
            status="AVAILABLE",
            error_message=None,
            available_at=_time(10, 15, 2),
            created_at=_time(10, 15, 2),
            updated_at=_time(10, 15, 2),
        )
    )


def _real_attempt(
    session: Session, instruction_id: str
) -> BasketGenerationAttempt | None:
    return session.scalar(
        select(BasketGenerationAttempt).where(
            BasketGenerationAttempt.instruction_id == instruction_id,
            BasketGenerationAttempt.status == "SUCCEEDED",
        )
    )


# ---------- 场景状态机 ----------


def reset_scenario(session: Session, scenario_id: str) -> DemoScenarioState:
    if scenario_id != SCENARIO_ID:
        raise _not_found()
    state = session.get(DemoScenarioState, scenario_id)
    _cleanup_real_rows(session)
    _ensure_real_seed(session)
    if state is None:
        now = utc_now()
        state = DemoScenarioState(
            scenario_id=scenario_id,
            current_step=DemoScenarioStep.V1_BASKET_EXECUTING,
            scenario_time=STEP_TIMES[DemoScenarioStep.V1_BASKET_EXECUTING],
            scenario_version=1,
            row_revision=1,
            real_v1_instruction_id=REAL_V1_INSTRUCTION_ID,
            created_at=now,
            updated_at=now,
        )
        session.add(state)
        session.flush()
        return state

    if (
        state.current_step is DemoScenarioStep.V1_BASKET_EXECUTING
        and state.scenario_version == 1
        and state.cancel_request_id is None
        and state.rebuild_request_id is None
    ):
        state.real_v1_instruction_id = REAL_V1_INSTRUCTION_ID
        return state

    for _attempt in range(2):
        try:
            return _atomic_update(
                session,
                state,
                step=DemoScenarioStep.V1_BASKET_EXECUTING,
                scenario_time=STEP_TIMES[DemoScenarioStep.V1_BASKET_EXECUTING],
                scenario_version=1,
                cancel_request_id=None,
                cancel_actor_id=None,
                rebuild_request_id=None,
                rebuild_actor_id=None,
                rebuild_reason=None,
                real_v1_instruction_id=REAL_V1_INSTRUCTION_ID,
                real_v2_instruction_id=None,
                real_attempt_id=None,
            )
        except _VersionConflict as exc:
            state = exc.current
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def get_scenario(session: Session, scenario_id: str) -> DemoScenarioState:
    return _get_state(session, scenario_id)


def publish_v2(session: Session, scenario_id: str) -> DemoScenarioState:
    state = _get_state(session, scenario_id)
    for _attempt in range(2):
        if state.current_step is DemoScenarioStep.V1_BASKET_EXECUTING:
            _ensure_real_seed(session)
            _ensure_real_signal_v2(session)
            try:
                return _atomic_update(
                    session,
                    state,
                    step=DemoScenarioStep.V2_AVAILABLE,
                    scenario_time=STEP_TIMES[DemoScenarioStep.V2_AVAILABLE],
                    scenario_version=state.scenario_version + 1,
                )
            except _VersionConflict as exc:
                state = exc.current
                continue
        if state.current_step is DemoScenarioStep.REBUILD_SUCCEEDED:
            raise _invalid_transition(state, "publish-v2")
        if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]:
            return state
        raise _invalid_transition(state, "publish-v2")
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def stop_and_cancel(
    session: Session,
    scenario_id: str,
    *,
    request_id: str,
    actor_id: str,
) -> DemoScenarioState:
    state = _get_state(session, scenario_id)
    for _attempt in range(2):
        if state.cancel_request_id is not None:
            if state.cancel_request_id == request_id:
                return state
            raise _request_conflict("当前场景已经接受其他停止撤单请求")
        if state.current_step is not DemoScenarioStep.V2_AVAILABLE:
            raise _invalid_transition(state, "stop-and-cancel")
        try:
            return _atomic_update(
                session,
                state,
                step=DemoScenarioStep.CANCELLATION_REQUESTED,
                scenario_time=STEP_TIMES[DemoScenarioStep.CANCELLATION_REQUESTED],
                scenario_version=state.scenario_version + 1,
                cancel_request_id=request_id,
                cancel_actor_id=actor_id,
            )
        except _VersionConflict as exc:
            state = exc.current
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def advance_cancellation(session: Session, scenario_id: str) -> DemoScenarioState:
    state = _get_state(session, scenario_id)
    for _attempt in range(2):
        target = {
            DemoScenarioStep.CANCELLATION_REQUESTED: DemoScenarioStep.CANCELLATION_PARTIAL,
            DemoScenarioStep.CANCELLATION_PARTIAL: DemoScenarioStep.CANCELLATION_COMPLETED,
        }.get(state.current_step)
        if target is None:
            if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_COMPLETED]:
                return state
            raise _invalid_transition(state, "advance-cancellation")
        try:
            return _atomic_update(
                session,
                state,
                step=target,
                scenario_time=STEP_TIMES[target],
                scenario_version=state.scenario_version + 1,
            )
        except _VersionConflict:
            raise BusinessError(
                "DEMO_SCENARIO_VERSION_CONFLICT",
                "Demo场景状态已被并发更新",
                http_status=409,
            ) from None
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def refresh_account(session: Session, scenario_id: str) -> DemoScenarioState:
    state = _get_state(session, scenario_id)
    for _attempt in range(2):
        if state.current_step is DemoScenarioStep.CANCELLATION_COMPLETED:
            try:
                return _atomic_update(
                    session,
                    state,
                    step=DemoScenarioStep.ACCOUNT_REFRESHED,
                    scenario_time=STEP_TIMES[DemoScenarioStep.ACCOUNT_REFRESHED],
                    scenario_version=state.scenario_version + 1,
                )
            except _VersionConflict as exc:
                state = exc.current
                continue
        if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.ACCOUNT_REFRESHED]:
            return state
        raise _invalid_transition(state, "refresh-account")
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def rebuild_scenario(
    session: Session,
    scenario_id: str,
    *,
    request_id: str,
    actor_id: str,
    reason: str,
) -> DemoScenarioState:
    state = _get_state(session, scenario_id)
    try:
        rebuild_reason = DemoRebuildReason(reason)
    except ValueError as exc:
        raise BusinessError(
            "DEMO_INVALID_REBUILD_REASON", "不支持的重新生成原因", http_status=422
        ) from exc

    for _attempt in range(2):
        if state.rebuild_request_id is not None:
            if state.rebuild_request_id == request_id:
                return state
            raise _request_conflict("当前场景已经使用其他请求完成重新生成")
        readiness = build_rebuild_readiness(session, state)
        if not readiness["allowed"]:
            raise DemoRebuildNotReady(readiness["blocking_reasons"])
        if state.current_step is not DemoScenarioStep.ACCOUNT_REFRESHED:
            raise _invalid_transition(state, "rebuild")
        # 真实链路：调用真实的指令重建服务生成 v2 篮子 + 行为日志 + 生成尝试。
        _ensure_real_seed(session)
        _ensure_real_signal_v2(session)
        rebuilt = rebuild_instruction(
            session,
            state.real_v1_instruction_id or REAL_V1_INSTRUCTION_ID,
            reason=rebuild_reason.value,
            actor=actor_id,
            request_id=request_id,
            now=STEP_TIMES[DemoScenarioStep.REBUILD_SUCCEEDED],
            id_factory=_demo_id_factory,
            attempt_id_factory=_demo_attempt_id_factory(REAL_V2_ATTEMPT_ID),
            signal=session.get(StrategySignal, REAL_V2_SIGNAL_ID),
        )
        attempt = _real_attempt(session, rebuilt.instruction_id)
        try:
            return _atomic_update(
                session,
                state,
                step=DemoScenarioStep.REBUILD_SUCCEEDED,
                scenario_time=STEP_TIMES[DemoScenarioStep.REBUILD_SUCCEEDED],
                scenario_version=state.scenario_version + 1,
                rebuild_request_id=request_id,
                rebuild_actor_id=actor_id,
                rebuild_reason=rebuild_reason.value,
                real_v2_instruction_id=rebuilt.instruction_id,
                real_attempt_id=attempt.id if attempt else None,
            )
        except _VersionConflict as exc:
            state = exc.current
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


# ---------- 派生输出（读真实行） ----------


def _signal(session: Session, signal_id: str) -> dict:
    row = session.get(StrategySignal, signal_id)
    if row is None:
        return {
            "signal_id": signal_id,
            "status": "AVAILABLE",
            "signal_time": to_business_iso(_time(9, 20), TIMEZONE),
            "available_at": to_business_iso(_time(9, 20), TIMEZONE),
            "weights": V1_WEIGHTS,
        }
    return {
        "signal_id": row.id,
        "status": row.status.value,
        "signal_time": to_business_iso(row.signal_time, TIMEZONE),
        "available_at": to_business_iso(row.available_at, TIMEZONE),
        "weights": row.weights_snapshot,
    }


def _order_guard(state: DemoScenarioState) -> dict:
    step = state.current_step
    if STEP_ORDER[step] < STEP_ORDER[DemoScenarioStep.CANCELLATION_REQUESTED]:
        values = (4, 0, 0, False)
    elif step is DemoScenarioStep.CANCELLATION_REQUESTED:
        values = (0, 4, 0, True)
    elif step is DemoScenarioStep.CANCELLATION_PARTIAL:
        values = (0, 2, 2, True)
    else:
        values = (0, 0, 4, True)
    return {
        "reported_count": values[0],
        "pending_cancel_count": values[1],
        "canceled_count": values[2],
        "cancel_failed_count": 0,
        "submission_stopped": values[3],
    }


def _account_snapshot(session: Session, state: DemoScenarioState) -> dict | None:
    if STEP_ORDER[state.current_step] < STEP_ORDER[DemoScenarioStep.ACCOUNT_REFRESHED]:
        return None
    account = session.get(TradeAccount, REAL_ACCOUNT_ID)
    if account is None:
        return None
    holdings = account.holdings_snapshot or []
    total_assets = as_decimal(account.total_assets)
    invested = sum(
        (as_decimal(entry["market_value"]) for entry in holdings if "market_value" in entry),
        Decimal("0"),
    )
    return {
        "snapshot_id": f"SNAP-DEMO-{ensure_utc(state.scenario_time).astimezone(business_timezone(TIMEZONE)):%H%M%S}",
        "total_assets": format(total_assets, "f"),
        "available_cash": format(total_assets - invested, "f"),
        "position_updated_at": to_business_iso(state.scenario_time, TIMEZONE),
        "cash_updated_at": to_business_iso(state.scenario_time, TIMEZONE),
        "contains_frozen_positions": any(
            int(entry.get("sellable_quantity", 0)) < int(entry["quantity"])
            for entry in holdings
        ),
        "contains_frozen_cash": False,
        "positions": [dict(entry) for entry in holdings],
    }


def _config_snapshot(session: Session) -> dict:
    config = latest_config(session, REAL_ACCOUNT_ID, REAL_STRATEGY_ID)
    if config is None:
        return {"valid": False}
    return {
        "config_id": str(config.id),
        "account_id": config.account_id,
        "strategy_id": config.strategy_id,
        "version": config.version,
        "config_snapshot": config.config_snapshot,
        "enabled": config.enabled,
        "updated_at": to_business_iso(config.updated_at, TIMEZONE),
        "valid": config.enabled,
    }
def calculate_rebuild_readiness(
    *,
    scenario_step: DemoScenarioStep,
    scenario_time: datetime,
    latest_available_signal: dict | None,
    order_guard: dict,
    account_snapshot: dict | None,
    config_snapshot: dict,
    generator_available: bool = True,
    generation_in_progress: bool = False,
) -> dict:
    if scenario_step is DemoScenarioStep.REBUILD_SUCCEEDED:
        codes = ["SCENARIO_REBUILD_COMPLETED"]
    else:
        codes = []
        if latest_available_signal is None:
            codes.append("NO_AVAILABLE_SIGNAL")
        if not order_guard["submission_stopped"]:
            codes.append("BASKET_NOT_STOPPED")
        if order_guard["reported_count"] != 0:
            codes.append("ACTIVE_REPORTED_ORDERS")
        if order_guard["pending_cancel_count"] != 0:
            codes.append("PENDING_CANCEL_ORDERS")
        if account_snapshot is None:
            codes.append("ACCOUNT_SNAPSHOT_MISSING")
        else:
            now = ensure_utc(scenario_time)
            position_time = ensure_utc(datetime.fromisoformat(account_snapshot["position_updated_at"]))
            cash_time = ensure_utc(datetime.fromisoformat(account_snapshot["cash_updated_at"]))
            if (now - position_time).total_seconds() > 120 or (now - cash_time).total_seconds() > 120:
                codes.append("ACCOUNT_SNAPSHOT_STALE")
        if not config_snapshot["valid"]:
            codes.append("CONFIG_INVALID")
        if not generator_available:
            codes.append("GENERATOR_UNAVAILABLE")
        if generation_in_progress:
            codes.append("GENERATION_IN_PROGRESS")
    reasons = [{"code": code, "message": BLOCKING_MESSAGES[code]} for code in codes]
    return {"allowed": not reasons, "blocking_reasons": reasons}


def build_rebuild_readiness(session: Session, state: DemoScenarioState) -> dict:
    is_v2 = STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]
    latest = _signal(session, REAL_V2_SIGNAL_ID if is_v2 else REAL_V1_SIGNAL_ID)
    return calculate_rebuild_readiness(
        scenario_step=state.current_step,
        scenario_time=state.scenario_time,
        latest_available_signal=latest,
        order_guard=_order_guard(state),
        account_snapshot=_account_snapshot(session, state),
        config_snapshot=_config_snapshot(session),
    )


def generation_identity(*, attempt_id: str, status: str, basket_id: str | None) -> dict:
    return {
        "attempt_id": attempt_id,
        "basket_id": basket_id if status == "SUCCEEDED" else None,
        "status": status,
    }


def _generation(session: Session, state: DemoScenarioState) -> dict | None:
    if state.current_step is not DemoScenarioStep.REBUILD_SUCCEEDED:
        return None
    v2 = session.get(TradeInstruction, state.real_v2_instruction_id or REAL_V2_INSTRUCTION_ID)
    if v2 is None:
        return None
    adjustments = [
        {
            "symbol": item.symbol,
            "side": item.side,
            "quantity": item.planned_quantity,
            "price": format(item.reference_price, "f"),
            "amount": format(item.planned_amount, "f"),
        }
        for item in sorted(v2.items, key=lambda entry: entry.id)
    ]
    buys = [entry for entry in adjustments if entry["side"] == "BUY"]
    sells = [entry for entry in adjustments if entry["side"] == "SELL"]
    return {
        **generation_identity(
            attempt_id=state.real_attempt_id or REAL_V2_ATTEMPT_ID,
            status="SUCCEEDED",
            basket_id=v2.instruction_id,
        ),
        "trigger_type": "MANUAL_REBUILD",
        "generated_at": to_business_iso(v2.generated_at, TIMEZONE),
        "theoretical_adjustments": adjustments,
        "executable_orders": adjustments,
        "excluded_items": [],
        "warnings": [],
        "totals": {
            "buy_amount": format(
                sum((Decimal(entry["amount"]) for entry in buys), Decimal("0")), "f"
            ),
            "sell_amount": format(
                sum((Decimal(entry["amount"]) for entry in sells), Decimal("0")), "f"
            ),
        },
    }
def _behavior_logs(session: Session, state: DemoScenarioState) -> list[dict]:
    """行为日志：真实事件取真实行（尝试 ID/篮子 ID/时间），叙事事件由场景状态推导。"""
    logs: list[dict] = []
    v1 = session.get(TradeInstruction, state.real_v1_instruction_id or REAL_V1_INSTRUCTION_ID)
    v2 = session.get(TradeInstruction, state.real_v2_instruction_id) if state.real_v2_instruction_id else None
    v1_attempt = _real_attempt(session, v1.instruction_id) if v1 else None
    v2_attempt = _real_attempt(session, v2.instruction_id) if v2 else None

    def add(
        number: int,
        event_type: str,
        actor_type: str,
        actor_id: str,
        occurred_at: datetime,
        result: str = "SUCCEEDED",
        details: dict | None = None,
    ) -> None:
        logs.append(
            {
                "log_id": f"LOG-DEMO-{number:03d}",
                "event_type": event_type,
                "actor_type": actor_type,
                "actor_id": actor_id,
                "occurred_at": to_business_iso(occurred_at, TIMEZONE),
                "result": result,
                "details": details or {},
            }
        )

    signal_v1 = session.get(StrategySignal, REAL_V1_SIGNAL_ID)
    if signal_v1 is not None:
        add(
            1,
            "V1_SIGNAL_AVAILABLE",
            "SYSTEM",
            "demo_system",
            signal_v1.available_at or signal_v1.signal_time,
            details={"signal_id": signal_v1.id},
        )
    if v1 is not None:
        add(
            2,
            "V1_BASKET_AUTO_GENERATED",
            "SYSTEM",
            "demo_system",
            v1.generated_at,
            details={
                "attempt_id": v1_attempt.id if v1_attempt else REAL_V1_ATTEMPT_ID,
                "basket_id": v1.instruction_id,
            },
        )
    signal_v2 = session.get(StrategySignal, REAL_V2_SIGNAL_ID)
    if (
        STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]
        and signal_v2 is not None
    ):
        add(
            3,
            "V2_SIGNAL_AVAILABLE",
            "SYSTEM",
            "demo_system",
            signal_v2.available_at or signal_v2.signal_time,
            details={"signal_id": signal_v2.id},
        )
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_REQUESTED]:
        add(
            4,
            "BASKET_STOP_AND_CANCEL_REQUESTED",
            "TRADER",
            state.cancel_actor_id,
            STEP_TIMES[DemoScenarioStep.CANCELLATION_REQUESTED],
            details={"request_id": state.cancel_request_id},
        )
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_PARTIAL]:
        add(
            5,
            "CANCELLATION_PROGRESS_UPDATED",
            "SYSTEM",
            "demo_system",
            STEP_TIMES[DemoScenarioStep.CANCELLATION_PARTIAL],
            details={"canceled_count": 2, "pending_cancel_count": 2},
        )
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_COMPLETED]:
        add(
            6,
            "CANCELLATION_COMPLETED",
            "SYSTEM",
            "demo_system",
            STEP_TIMES[DemoScenarioStep.CANCELLATION_COMPLETED],
            details={"canceled_count": 4},
        )
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.ACCOUNT_REFRESHED]:
        add(
            7,
            "ACCOUNT_SNAPSHOT_REFRESHED",
            "SYSTEM",
            "demo_system",
            STEP_TIMES[DemoScenarioStep.ACCOUNT_REFRESHED],
            details={"snapshot_id": f"SNAP-DEMO-{ensure_utc(state.scenario_time).astimezone(business_timezone(TIMEZONE)):%H%M%S}"},
        )
    if state.current_step is DemoScenarioStep.REBUILD_SUCCEEDED:
        add(
            8,
            "MANUAL_REBUILD_REQUESTED",
            "TRADER",
            state.rebuild_actor_id,
            STEP_TIMES[DemoScenarioStep.REBUILD_SUCCEEDED],
            details={
                "request_id": state.rebuild_request_id,
                "reason": state.rebuild_reason,
            },
        )
        if v2 is not None:
            add(
                9,
                "BASKET_REBUILD_SUCCEEDED",
                "SYSTEM",
                "demo_system",
                v2.generated_at,
                details={
                    "attempt_id": v2_attempt.id if v2_attempt else REAL_V2_ATTEMPT_ID,
                    "basket_id": v2.instruction_id,
                },
            )
    return logs
def serialize_scenario(session: Session, state: DemoScenarioState) -> dict:
    is_v2 = STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]
    is_rebuilt = state.current_step is DemoScenarioStep.REBUILD_SUCCEEDED
    order_guard = _order_guard(state)
    v1 = session.get(TradeInstruction, state.real_v1_instruction_id or REAL_V1_INSTRUCTION_ID)
    v1_attempt = _real_attempt(session, v1.instruction_id) if v1 else None
    v2 = session.get(TradeInstruction, state.real_v2_instruction_id or REAL_V2_INSTRUCTION_ID) if is_rebuilt else None
    v2_attempt = _real_attempt(session, v2.instruction_id) if v2 else None
    current_basket = {
        "basket_id": (state.real_v2_instruction_id or REAL_V2_INSTRUCTION_ID) if is_rebuilt else (state.real_v1_instruction_id or REAL_V1_INSTRUCTION_ID),
        "used_signal_id": REAL_V2_SIGNAL_ID if is_rebuilt else REAL_V1_SIGNAL_ID,
        "trigger_type": "MANUAL_REBUILD" if is_rebuilt else "AUTO_SIGNAL",
        "generation_attempt_id": (v2_attempt.id if v2_attempt else (state.real_attempt_id or REAL_V2_ATTEMPT_ID)) if is_rebuilt else (v1_attempt.id if v1_attempt else REAL_V1_ATTEMPT_ID),
        "generated_at": to_business_iso(v2.generated_at, TIMEZONE) if v2 else (to_business_iso(v1.generated_at, TIMEZONE) if v1 else "2026-07-30T09:20:02+08:00"),
        "execution_started_at": None if is_rebuilt else "2026-07-30T09:31:00+08:00",
        "status": (
            "GENERATED" if is_rebuilt else
            "STOPPED" if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_COMPLETED] else
            "CANCELLING" if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_REQUESTED] else
            "EXECUTING"
        ),
        "has_fills": not is_rebuilt,
        "submission_stopped": order_guard["submission_stopped"],
    }
    latest_signal = _signal(session, REAL_V2_SIGNAL_ID if is_v2 else REAL_V1_SIGNAL_ID)
    return {
        "scenario_id": state.scenario_id,
        "scenario_step": state.current_step.value,
        "scenario_time": to_business_iso(state.scenario_time, TIMEZONE),
        "scenario_version": state.scenario_version,
        "strategy": {"strategy_id": REAL_STRATEGY_ID, "strategy_name": "四标的权重演示策略"},
        "account": {"account_id": REAL_ACCOUNT_ID, "product_id": "DEMO_PRODUCT_STOCK_BROKER", "alpha": "500A@PM-DEMO"},
        "latest_signal": latest_signal,
        "latest_available_signal": latest_signal,
        "current_basket": current_basket,
        "order_guard": order_guard,
        "account_snapshot": _account_snapshot(session, state),
        "config_snapshot": _config_snapshot(session),
        "generation": _generation(session, state),
        "rebuild_readiness": build_rebuild_readiness(session, state),
        "behavior_logs": _behavior_logs(session, state),
    }