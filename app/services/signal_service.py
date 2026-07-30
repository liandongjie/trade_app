from copy import deepcopy
from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.signal_lifecycle import SignalStatus
from app.models import Strategy, StrategySignal
from app.services.errors import BusinessError
from app.utils.time import ensure_utc, utc_now


def _get_signal(session: Session, signal_id: str) -> StrategySignal:
    signal = session.get(StrategySignal, signal_id)
    if signal is None:
        raise BusinessError("SIGNAL_NOT_FOUND", "策略信号不存在", http_status=404)
    return signal


def _require_strategy(session: Session, strategy_id: str) -> Strategy:
    strategy = session.get(Strategy, strategy_id)
    if strategy is None:
        raise BusinessError("STRATEGY_NOT_FOUND", "策略不存在", http_status=404)
    return strategy


def start_signal_update(
    session: Session,
    *,
    strategy_id: str,
    signal_time: datetime,
    weights_snapshot: list[dict],
    signal_id: str | None = None,
    now=None,
) -> StrategySignal:
    _require_strategy(session, strategy_id)
    next_id = signal_id or f"SIG-{uuid4()}"
    if session.get(StrategySignal, next_id) is not None:
        raise BusinessError(
            "SIGNAL_ID_ALREADY_EXISTS",
            "策略信号ID已存在",
            http_status=409,
        )
    changed_at = ensure_utc(now or utc_now())
    signal = StrategySignal(
        id=next_id,
        strategy_id=strategy_id,
        signal_time=ensure_utc(signal_time),
        weights_snapshot=deepcopy(weights_snapshot),
        status=SignalStatus.UPDATING,
        error_message=None,
        available_at=None,
        created_at=changed_at,
        updated_at=changed_at,
    )
    session.add(signal)
    session.flush()
    return signal


def mark_signal_available(
    session: Session,
    signal_id: str,
    *,
    now=None,
) -> StrategySignal:
    signal = _get_signal(session, signal_id)
    if signal.status is SignalStatus.AVAILABLE:
        return signal
    if signal.status is not SignalStatus.UPDATING:
        raise BusinessError(
            "INVALID_SIGNAL_STATE_TRANSITION",
            f"状态 {signal.status.value} 不允许标记为 AVAILABLE",
            http_status=409,
        )
    changed_at = ensure_utc(now or utc_now())
    signal.status = SignalStatus.AVAILABLE
    signal.error_message = None
    signal.available_at = changed_at
    signal.updated_at = changed_at
    session.flush()
    return signal


def mark_signal_failed(
    session: Session,
    signal_id: str,
    *,
    error_message: str,
    now=None,
) -> StrategySignal:
    normalized_error = error_message.strip()
    if not normalized_error:
        raise BusinessError(
            "SIGNAL_FAILURE_REASON_REQUIRED",
            "信号失败原因不能为空",
            http_status=422,
        )
    signal = _get_signal(session, signal_id)
    if signal.status is SignalStatus.FAILED:
        if signal.error_message == normalized_error:
            return signal
        raise BusinessError(
            "INVALID_SIGNAL_STATE_TRANSITION",
            "FAILED信号不能覆盖原失败原因",
            http_status=409,
        )
    if signal.status is not SignalStatus.UPDATING:
        raise BusinessError(
            "INVALID_SIGNAL_STATE_TRANSITION",
            f"状态 {signal.status.value} 不允许标记为 FAILED",
            http_status=409,
        )
    changed_at = ensure_utc(now or utc_now())
    signal.status = SignalStatus.FAILED
    signal.error_message = normalized_error
    signal.available_at = None
    signal.updated_at = changed_at
    session.flush()
    return signal


def get_latest_available_signal(session: Session, strategy_id: str) -> StrategySignal:
    _require_strategy(session, strategy_id)
    signal = session.scalar(
        select(StrategySignal)
        .where(
            StrategySignal.strategy_id == strategy_id,
            StrategySignal.status == SignalStatus.AVAILABLE,
        )
        .order_by(
            StrategySignal.signal_time.desc(),
            StrategySignal.available_at.desc(),
            StrategySignal.created_at.desc(),
            StrategySignal.id.desc(),
        )
        .limit(1)
    )
    if signal is None:
        raise BusinessError(
            "LATEST_AVAILABLE_SIGNAL_NOT_FOUND",
            "该策略暂无成功可用信号",
            http_status=404,
        )
    return signal
