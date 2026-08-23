from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.domain.state_machine import InstructionStatus
from app.models import Strategy, StrategySignal, TradeAccount, TradeInstruction
from app.services.errors import BusinessError
from app.utils.time import business_day_utc_range


def list_instructions(
    session: Session,
    *,
    strategy_id: str | None = None,
    account_id: str | None = None,
    status: InstructionStatus | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    instruction_id: str | None = None,
    include_history: bool = False,
    limit: int | None = None,
    cursor_after: tuple[datetime, str] | None = None,
) -> tuple[list[TradeInstruction], bool]:
    # 列表只需要明细做方向进度展示；行为日志留在详情接口，避免每页多一次子查询。
    statement = select(TradeInstruction).options(selectinload(TradeInstruction.items))
    if strategy_id:
        statement = statement.where(TradeInstruction.strategy_id == strategy_id)
    if account_id:
        statement = statement.where(TradeInstruction.account_id == account_id)
    if status:
        statement = statement.where(TradeInstruction.status == status)
    if start_time:
        statement = statement.where(TradeInstruction.generated_at >= start_time)
    if end_time:
        statement = statement.where(TradeInstruction.generated_at < end_time)
    if instruction_id:
        statement = statement.where(TradeInstruction.instruction_id == instruction_id)
    if not include_history:
        statement = statement.where(TradeInstruction.replaced_by_id.is_(None))
    if cursor_after is not None:
        cursor_time, cursor_id = cursor_after
        statement = statement.where(
            or_(
                TradeInstruction.generated_at < cursor_time,
                and_(
                    TradeInstruction.generated_at == cursor_time,
                    TradeInstruction.instruction_id < cursor_id,
                ),
            )
        )
    statement = statement.order_by(
        TradeInstruction.generated_at.desc(), TradeInstruction.instruction_id.desc()
    )
    if limit is not None:
        rows = list(session.scalars(statement.limit(limit + 1)))
        has_more = len(rows) > limit
        return rows[:limit], has_more
    return list(session.scalars(statement)), False


def get_instruction_detail(session: Session, instruction_id: str) -> TradeInstruction:
    instruction = session.scalar(
        select(TradeInstruction)
        .where(TradeInstruction.instruction_id == instruction_id)
        .options(
            selectinload(TradeInstruction.items),
            selectinload(TradeInstruction.events),
        )
    )
    if instruction is None:
        raise BusinessError("INSTRUCTION_NOT_FOUND", "交易指令不存在", http_status=404)
    return instruction


def version_chain(session: Session, instruction: TradeInstruction) -> list[TradeInstruction]:
    chain = [instruction]
    current = instruction
    while current.rebuild_from_id:
        current = session.get(TradeInstruction, current.rebuild_from_id)
        if current is None:
            break
        chain.insert(0, current)
    current = instruction
    while current.replaced_by_id:
        current = session.get(TradeInstruction, current.replaced_by_id)
        if current is None:
            break
        chain.append(current)
    return chain


def dashboard_summary(session: Session, timezone_name: str) -> dict:
    start, end = business_day_utc_range(timezone_name)
    signal_count = session.scalar(
        select(func.count()).select_from(StrategySignal).where(
            StrategySignal.signal_time >= start,
            StrategySignal.signal_time < end,
        )
    )
    rows = session.execute(
        select(TradeInstruction.status, func.count())
        .where(
            TradeInstruction.generated_at >= start,
            TradeInstruction.generated_at < end,
            TradeInstruction.replaced_by_id.is_(None),
        )
        .group_by(TradeInstruction.status)
    )
    counts = {status.value: 0 for status in InstructionStatus}
    counts.update({status.value: count for status, count in rows})
    return {"today_signal_count": signal_count, "instruction_counts": counts}


def list_strategies(session: Session) -> list[Strategy]:
    return list(session.scalars(select(Strategy).order_by(Strategy.id)))


def list_accounts(session: Session) -> list[TradeAccount]:
    return list(session.scalars(select(TradeAccount).order_by(TradeAccount.id)))


def list_signals(session: Session) -> list[StrategySignal]:
    return list(
        session.scalars(
            select(StrategySignal).order_by(
                StrategySignal.signal_time.desc(),
                StrategySignal.created_at.desc(),
                StrategySignal.id.desc(),
            )
        )
    )
