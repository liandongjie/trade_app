from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain.demo_scenario import DemoRebuildReason, DemoScenarioStep
from app.models import DemoScenarioState
from app.services.errors import BusinessError
from app.utils.time import ensure_utc, to_business_iso, utc_now


SCENARIO_ID = "DEMO-REBUILD-001"
TIMEZONE = "Asia/Shanghai"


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
    {"symbol": "SIM001.SZ", "target_weight": "0.250", "reference_price": "10.00"},
    {"symbol": "SIM002.SZ", "target_weight": "0.250", "reference_price": "20.00"},
    {"symbol": "SIM003.SZ", "target_weight": "0.250", "reference_price": "25.00"},
    {"symbol": "SIM004.SZ", "target_weight": "0.250", "reference_price": "50.00"},
]

V2_WEIGHTS = [
    {"symbol": "SIM001.SZ", "target_weight": "0.100", "reference_price": "10.00"},
    {"symbol": "SIM002.SZ", "target_weight": "0.100", "reference_price": "20.00"},
    {"symbol": "SIM003.SZ", "target_weight": "0.100", "reference_price": "25.00"},
    {"symbol": "SIM004.SZ", "target_weight": "0.700", "reference_price": "50.00"},
]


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


def reset_scenario(session: Session, scenario_id: str) -> DemoScenarioState:
    if scenario_id != SCENARIO_ID:
        raise _not_found()
    state = session.get(DemoScenarioState, scenario_id)
    if state is None:
        now = utc_now()
        state = DemoScenarioState(
            scenario_id=scenario_id,
            current_step=DemoScenarioStep.V1_BASKET_EXECUTING,
            scenario_time=STEP_TIMES[DemoScenarioStep.V1_BASKET_EXECUTING],
            scenario_version=1,
            row_revision=1,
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
        readiness = build_rebuild_readiness(state)
        if not readiness["allowed"]:
            raise DemoRebuildNotReady(readiness["blocking_reasons"])
        if state.current_step is not DemoScenarioStep.ACCOUNT_REFRESHED:
            raise _invalid_transition(state, "rebuild")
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
            )
        except _VersionConflict as exc:
            state = exc.current
    raise BusinessError(
        "DEMO_SCENARIO_VERSION_CONFLICT", "Demo场景状态已被并发更新", http_status=409
    )


def _signal(signal_id: str) -> dict:
    is_v2 = signal_id == "SIG-DEMO-V2"
    return {
        "signal_id": signal_id,
        "status": "AVAILABLE",
        "signal_time": to_business_iso(_time(10, 15) if is_v2 else _time(9, 20), TIMEZONE),
        "available_at": to_business_iso(
            _time(10, 15, 2) if is_v2 else _time(9, 20), TIMEZONE
        ),
        "weights": V2_WEIGHTS if is_v2 else V1_WEIGHTS,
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


def _account_snapshot(state: DemoScenarioState) -> dict | None:
    if STEP_ORDER[state.current_step] < STEP_ORDER[DemoScenarioStep.ACCOUNT_REFRESHED]:
        return None
    return {
        "snapshot_id": "SNAP-DEMO-101705",
        "total_assets": "10000000.00",
        "available_cash": "4000000.00",
        "position_updated_at": "2026-07-30T10:17:05+08:00",
        "cash_updated_at": "2026-07-30T10:17:04+08:00",
        "contains_frozen_positions": False,
        "contains_frozen_cash": False,
        "positions": [
            {"symbol": "SIM001.SZ", "quantity": 150000, "price": "10.00", "market_value": "1500000.00", "sellable_quantity": 0},
            {"symbol": "SIM002.SZ", "quantity": 75000, "price": "20.00", "market_value": "1500000.00", "sellable_quantity": 0},
            {"symbol": "SIM003.SZ", "quantity": 60000, "price": "25.00", "market_value": "1500000.00", "sellable_quantity": 0},
            {"symbol": "SIM004.SZ", "quantity": 30000, "price": "50.00", "market_value": "1500000.00", "sellable_quantity": 30000},
        ],
    }


def _config_snapshot() -> dict:
    return {
        "config_id": "CFG-DEMO-001",
        "product_id": "DEMO_PRODUCT_STOCK_BROKER",
        "account_id": "ACC-DEMO-01",
        "alpha": "500A@PM-DEMO",
        "sub_strategy": "SUB-DEMO-01",
        "enabled": True,
        "signal_type": "WEIGHT",
        "bmk": "Asset",
        "coefficient": "1.000",
        "forbidden_symbols": [],
        "trade_start_time": "09:30:00",
        "trade_end_time": "15:00:00",
        "updated_at": "2026-07-30T09:15:00+08:00",
        "valid": True,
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


def build_rebuild_readiness(state: DemoScenarioState) -> dict:
    latest = _signal("SIG-DEMO-V2" if STEP_ORDER[state.current_step] >= 1 else "SIG-DEMO-V1")
    return calculate_rebuild_readiness(
        scenario_step=state.current_step,
        scenario_time=state.scenario_time,
        latest_available_signal=latest,
        order_guard=_order_guard(state),
        account_snapshot=_account_snapshot(state),
        config_snapshot=_config_snapshot(),
    )


def generation_identity(*, attempt_id: str, status: str, basket_id: str | None) -> dict:
    return {
        "attempt_id": attempt_id,
        "basket_id": basket_id if status == "SUCCEEDED" else None,
        "status": status,
    }


def _generation(state: DemoScenarioState) -> dict | None:
    if state.current_step is not DemoScenarioStep.REBUILD_SUCCEEDED:
        return None
    return {
        **generation_identity(
            attempt_id="ATTEMPT-REBUILD-001",
            status="SUCCEEDED",
            basket_id="INS-DEMO-V2",
        ),
        "trigger_type": "MANUAL_REBUILD",
        "generated_at": "2026-07-30T10:17:21+08:00",
        "theoretical_adjustments": [
            {"symbol": "SIM001.SZ", "side": "SELL", "quantity": 50000, "price": "10.00", "amount": "500000.00"},
            {"symbol": "SIM002.SZ", "side": "SELL", "quantity": 25000, "price": "20.00", "amount": "500000.00"},
            {"symbol": "SIM003.SZ", "side": "SELL", "quantity": 20000, "price": "25.00", "amount": "500000.00"},
            {"symbol": "SIM004.SZ", "side": "BUY", "quantity": 110000, "price": "50.00", "amount": "5500000.00"},
        ],
        "executable_orders": [
            {"symbol": "SIM004.SZ", "side": "BUY", "quantity": 80000, "price": "50.00", "amount": "4000000.00"}
        ],
        "excluded_items": [
            {"symbol": "SIM001.SZ", "reason": "T1_NOT_SELLABLE"},
            {"symbol": "SIM002.SZ", "reason": "T1_NOT_SELLABLE"},
            {"symbol": "SIM003.SZ", "reason": "T1_NOT_SELLABLE"},
        ],
        "warnings": [
            {"code": "TARGET_NOT_FULLY_REACHED", "message": "可用资金不足，未完全达到SIM004.SZ目标权重"}
        ],
        "totals": {"buy_amount": "4000000.00", "sell_amount": "0.00"},
    }


def _behavior_logs(state: DemoScenarioState) -> list[dict]:
    logs = [
        {"log_id": "LOG-DEMO-001", "event_type": "V1_SIGNAL_AVAILABLE", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T09:20:00+08:00", "result": "SUCCEEDED", "details": {"signal_id": "SIG-DEMO-V1"}},
        {"log_id": "LOG-DEMO-002", "event_type": "V1_BASKET_AUTO_GENERATED", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T09:20:02+08:00", "result": "SUCCEEDED", "details": {"attempt_id": "ATTEMPT-AUTO-001", "basket_id": "INS-DEMO-V1"}},
    ]
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]:
        logs.append({"log_id": "LOG-DEMO-003", "event_type": "V2_SIGNAL_AVAILABLE", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T10:15:02+08:00", "result": "SUCCEEDED", "details": {"signal_id": "SIG-DEMO-V2"}})
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_REQUESTED]:
        logs.append({"log_id": "LOG-DEMO-004", "event_type": "BASKET_STOP_AND_CANCEL_REQUESTED", "actor_type": "TRADER", "actor_id": state.cancel_actor_id, "occurred_at": "2026-07-30T10:15:30+08:00", "result": "SUCCEEDED", "details": {"request_id": state.cancel_request_id}})
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_PARTIAL]:
        logs.append({"log_id": "LOG-DEMO-005", "event_type": "CANCELLATION_PROGRESS_UPDATED", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T10:16:00+08:00", "result": "SUCCEEDED", "details": {"canceled_count": 2, "pending_cancel_count": 2}})
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.CANCELLATION_COMPLETED]:
        logs.append({"log_id": "LOG-DEMO-006", "event_type": "CANCELLATION_COMPLETED", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T10:16:45+08:00", "result": "SUCCEEDED", "details": {"canceled_count": 4}})
    if STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.ACCOUNT_REFRESHED]:
        logs.append({"log_id": "LOG-DEMO-007", "event_type": "ACCOUNT_SNAPSHOT_REFRESHED", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T10:17:05+08:00", "result": "SUCCEEDED", "details": {"snapshot_id": "SNAP-DEMO-101705"}})
    if state.current_step is DemoScenarioStep.REBUILD_SUCCEEDED:
        logs.extend([
            {"log_id": "LOG-DEMO-008", "event_type": "MANUAL_REBUILD_REQUESTED", "actor_type": "TRADER", "actor_id": state.rebuild_actor_id, "occurred_at": "2026-07-30T10:17:20+08:00", "result": "SUCCEEDED", "details": {"request_id": state.rebuild_request_id, "reason": state.rebuild_reason}},
            {"log_id": "LOG-DEMO-009", "event_type": "BASKET_REBUILD_SUCCEEDED", "actor_type": "SYSTEM", "actor_id": "demo_system", "occurred_at": "2026-07-30T10:17:21+08:00", "result": "SUCCEEDED", "details": {"attempt_id": "ATTEMPT-REBUILD-001", "basket_id": "INS-DEMO-V2"}},
        ])
    return logs


def serialize_scenario(state: DemoScenarioState) -> dict:
    is_v2 = STEP_ORDER[state.current_step] >= STEP_ORDER[DemoScenarioStep.V2_AVAILABLE]
    is_rebuilt = state.current_step is DemoScenarioStep.REBUILD_SUCCEEDED
    order_guard = _order_guard(state)
    current_basket = {
        "basket_id": "INS-DEMO-V2" if is_rebuilt else "INS-DEMO-V1",
        "used_signal_id": "SIG-DEMO-V2" if is_rebuilt else "SIG-DEMO-V1",
        "trigger_type": "MANUAL_REBUILD" if is_rebuilt else "AUTO_SIGNAL",
        "generation_attempt_id": "ATTEMPT-REBUILD-001" if is_rebuilt else "ATTEMPT-AUTO-001",
        "generated_at": "2026-07-30T10:17:21+08:00" if is_rebuilt else "2026-07-30T09:20:02+08:00",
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
    latest_signal = _signal("SIG-DEMO-V2" if is_v2 else "SIG-DEMO-V1")
    return {
        "scenario_id": state.scenario_id,
        "scenario_step": state.current_step.value,
        "scenario_time": to_business_iso(state.scenario_time, TIMEZONE),
        "scenario_version": state.scenario_version,
        "strategy": {"strategy_id": "STRAT-ALPHA", "strategy_name": "四标的权重演示策略"},
        "account": {"account_id": "ACC-DEMO-01", "product_id": "DEMO_PRODUCT_STOCK_BROKER", "alpha": "500A@PM-DEMO"},
        "latest_signal": latest_signal,
        "latest_available_signal": latest_signal,
        "current_basket": current_basket,
        "order_guard": order_guard,
        "account_snapshot": _account_snapshot(state),
        "config_snapshot": _config_snapshot(),
        "generation": _generation(state),
        "rebuild_readiness": build_rebuild_readiness(state),
        "behavior_logs": _behavior_logs(state),
    }
