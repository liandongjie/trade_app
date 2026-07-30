from datetime import datetime

from sqlalchemy import func, select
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
) -> list[TradeInstruction]:
    statement = select(TradeInstruction).options(
        selectinload(TradeInstruction.items), selectinload(TradeInstruction.events)
    )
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
    return list(session.scalars(statement.order_by(TradeInstruction.generated_at.desc())))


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
    return list(
        session.scalars(
            select(TradeInstruction)
            .where(
                TradeInstruction.signal_id == instruction.signal_id,
                TradeInstruction.account_id == instruction.account_id,
            )
            .order_by(TradeInstruction.version)
        )
    )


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
