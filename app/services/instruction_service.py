from copy import deepcopy
from decimal import ROUND_DOWN, Decimal
from typing import Callable
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.domain.calculation import (
    HUNDRED,
    LOT_SIZE,
    as_decimal,
    calculate_basket,
    calculate_execution_progress,
    money,
)
from app.domain.state_machine import (
    Action,
    EventType,
    InstructionStatus,
    ItemStatus,
    action_is_allowed,
)
from app.models import (
    InstructionEvent,
    StrategyAccountBinding,
    StrategySignal,
    TradeAccount,
    TradeInstruction,
    TradeInstructionItem,
)
from app.services.errors import BusinessError
from app.utils.time import ensure_utc, utc_now


InstructionIdFactory = Callable[[str, str, int], str]


def _default_instruction_id(_signal_id: str, _account_id: str, _version: int) -> str:
    return f"INS-{uuid4()}"


def _get_instruction(session: Session, instruction_id: str) -> TradeInstruction:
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


def _has_execution(instruction: TradeInstruction) -> bool:
    return any(item.executed_quantity > 0 for item in instruction.items)


def _require_action(instruction: TradeInstruction, action: Action) -> None:
    # 所有写操作在首次修改前校验状态，确保非法流转不会留下事件或部分更新。
    has_execution = _has_execution(instruction)
    if (
        instruction.status is InstructionStatus.ERROR
        and action is Action.REBUILD
        and has_execution
    ):
        raise BusinessError(
            "PARTIAL_EXECUTION_REBUILD_UNSUPPORTED",
            "该异常指令已经发生部分成交，当前版本不支持直接重建，请先重试或人工处理",
            current_status=InstructionStatus.ERROR.value,
        )
    if not action_is_allowed(
        instruction.status, action, has_execution=has_execution
    ):
        raise BusinessError(
            "INVALID_STATE_TRANSITION",
            f"状态 {instruction.status.value} 不允许操作 {action.value}",
            current_status=instruction.status.value,
        )


def _event(
    instruction: TradeInstruction,
    event_type: EventType,
    from_status: InstructionStatus | None,
    to_status: InstructionStatus,
    *,
    actor: str,
    detail: dict | None = None,
    created_at=None,
) -> None:
    instruction.events.append(
        InstructionEvent(
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            actor=actor,
            detail=detail or {},
            created_at=ensure_utc(created_at or utc_now()),
        )
    )


def _detail_with_reason(reason: str | None, **detail) -> dict:
    if reason is not None:
        detail["reason"] = reason
    return detail


def _generation_context(account: TradeAccount) -> dict:
    # 快照必须深拷贝为纯 JSON 数据，后续账户变化不能污染历史指令。
    return {
        "total_assets": str(account.total_assets),
        "cash_reserve_ratio": str(account.cash_reserve_ratio),
        "holdings": deepcopy(account.holdings_snapshot),
        "constraints": deepcopy(account.constraints_snapshot),
    }


def _new_instruction(
    session: Session,
    *,
    signal: StrategySignal,
    account: TradeAccount,
    version: int,
    instruction_id: str,
    actor: str,
    generated_at,
    rebuild_from_id: str | None = None,
    add_generated_event: bool = True,
) -> TradeInstruction:
    context = _generation_context(account)
    basket = calculate_basket(
        total_assets=account.total_assets,
        cash_reserve_ratio=account.cash_reserve_ratio,
        holdings=context["holdings"],
        constraints=context["constraints"],
        weights=signal.weights_snapshot,
    )
    instruction = TradeInstruction(
        instruction_id=instruction_id,
        strategy_id=signal.strategy_id,
        signal_id=signal.id,
        account_id=account.id,
        version=version,
        rebuild_from_id=rebuild_from_id,
        generation_context=context,
        target_market_value=basket.target_market_value,
        planned_buy_amount=basket.planned_buy_amount,
        planned_sell_amount=basket.planned_sell_amount,
        amount_diff=basket.amount_diff,
        status=InstructionStatus.PENDING_CONFIRM,
        generated_at=ensure_utc(generated_at),
        updated_at=ensure_utc(generated_at),
    )
    for calculated in basket.items:
        instruction.items.append(
            TradeInstructionItem(
                symbol=calculated.symbol,
                symbol_name=calculated.symbol_name,
                side=calculated.side,
                planned_quantity=calculated.planned_quantity,
                executed_quantity=0,
                reference_price=calculated.reference_price,
                planned_amount=calculated.planned_amount,
                executed_amount=Decimal("0.00"),
                status=ItemStatus.PENDING,
            )
        )
    if add_generated_event:
        _event(
            instruction,
            EventType.GENERATED,
            None,
            InstructionStatus.PENDING_CONFIRM,
            actor=actor,
            detail={"signal_id": signal.id, "account_id": account.id},
            created_at=generated_at,
        )
    session.add(instruction)
    return instruction


def generate_instructions_for_signal(
    session: Session,
    signal: StrategySignal,
    *,
    actor: str = "demo_user",
    generated_at=None,
    id_factory: InstructionIdFactory = _default_instruction_id,
) -> list[TradeInstruction]:
    generated_at = ensure_utc(generated_at or utc_now())
    accounts = session.scalars(
        select(TradeAccount)
        .join(
            StrategyAccountBinding,
            StrategyAccountBinding.account_id == TradeAccount.id,
        )
        .where(
            StrategyAccountBinding.strategy_id == signal.strategy_id,
            StrategyAccountBinding.enabled.is_(True),
            TradeAccount.enabled.is_(True),
        )
        .order_by(TradeAccount.id)
    ).all()
    instructions = []
    for account in accounts:
        instructions.append(
            _new_instruction(
                session,
                signal=signal,
                account=account,
                version=1,
                instruction_id=id_factory(signal.id, account.id, 1),
                actor=actor,
                generated_at=generated_at,
            )
        )
    session.flush()
    return instructions


def confirm_instruction(
    session: Session,
    instruction_id: str,
    *,
    reason: str | None = None,
    actor: str = "demo_user",
    now=None,
) -> TradeInstruction:
    instruction = _get_instruction(session, instruction_id)
    _require_action(instruction, Action.CONFIRM)
    changed_at = ensure_utc(now or utc_now())
    previous = instruction.status
    instruction.status = InstructionStatus.CONFIRMED
    instruction.confirmed_at = changed_at
    instruction.updated_at = changed_at
    _event(
        instruction,
        EventType.CONFIRMED,
        previous,
        instruction.status,
        actor=actor,
        detail=_detail_with_reason(reason),
        created_at=changed_at,
    )
    session.flush()
    return instruction


def rebuild_instruction(
    session: Session,
    instruction_id: str,
    *,
    reason: str | None = None,
    actor: str = "demo_user",
    now=None,
    id_factory: InstructionIdFactory = _default_instruction_id,
) -> TradeInstruction:
    old = _get_instruction(session, instruction_id)
    _require_action(old, Action.REBUILD)
    if old.replaced_by_id is not None:
        raise BusinessError(
            "INSTRUCTION_ALREADY_REBUILT",
            "该旧指令已经重建",
            current_status=old.status.value,
        )
    account = session.get(TradeAccount, old.account_id)
    signal = session.get(StrategySignal, old.signal_id)
    version = session.scalar(
        select(func.max(TradeInstruction.version)).where(
            TradeInstruction.signal_id == old.signal_id,
            TradeInstruction.account_id == old.account_id,
        )
    ) + 1
    changed_at = ensure_utc(now or utc_now())
    new_id = id_factory(old.signal_id, old.account_id, version)
    # 重建必须创建新版本；旧版本的金额、明细和生成快照属于审计历史，禁止覆盖。
    new = _new_instruction(
        session,
        signal=signal,
        account=account,
        version=version,
        instruction_id=new_id,
        actor=actor,
        generated_at=changed_at,
        rebuild_from_id=old.instruction_id,
        add_generated_event=False,
    )
    # SQLite 会立即检查自关联外键；先插入新版本，再让旧版本指向它，仍属于同一事务。
    session.flush([new])
    previous = old.status
    old.status = InstructionStatus.REPLACED
    old.replaced_by_id = new.instruction_id
    old.updated_at = changed_at
    _event(
        old,
        EventType.REBUILT,
        previous,
        InstructionStatus.REPLACED,
        actor=actor,
        detail=_detail_with_reason(reason, replaced_by_id=new.instruction_id),
        created_at=changed_at,
    )
    _event(
        new,
        EventType.REBUILT,
        None,
        InstructionStatus.PENDING_CONFIRM,
        actor=actor,
        detail=_detail_with_reason(reason, rebuild_from_id=old.instruction_id),
        created_at=changed_at,
    )
    session.flush()
    return new


def cancel_instruction(
    session: Session,
    instruction_id: str,
    *,
    reason: str | None = None,
    actor: str = "demo_user",
    now=None,
) -> TradeInstruction:
    instruction = _get_instruction(session, instruction_id)
    _require_action(instruction, Action.CANCEL)
    changed_at = ensure_utc(now or utc_now())
    previous = instruction.status
    if previous is InstructionStatus.EXECUTING:
        target = InstructionStatus.PARTIALLY_CANCELED
        # 取消只停止剩余部分；已执行数量和金额是成交事实，绝不能回退。
        for item in instruction.items:
            if item.executed_quantity == 0:
                item.status = ItemStatus.CANCELED
            elif item.executed_quantity < item.planned_quantity:
                item.status = ItemStatus.PARTIALLY_CANCELED
            else:
                item.status = ItemStatus.COMPLETED
    else:
        target = InstructionStatus.CANCELED
        for item in instruction.items:
            item.status = ItemStatus.CANCELED
    instruction.status = target
    instruction.cancel_reason = reason
    instruction.updated_at = changed_at
    _event(
        instruction,
        EventType.CANCELED,
        previous,
        target,
        actor=actor,
        detail=_detail_with_reason(reason),
        created_at=changed_at,
    )
    session.flush()
    return instruction


def advance_execution(
    session: Session,
    instruction_id: str,
    *,
    target_progress: Decimal,
    actor: str = "demo_user",
    now=None,
) -> TradeInstruction:
    instruction = _get_instruction(session, instruction_id)
    _require_action(instruction, Action.ADVANCE_EXECUTION)
    target = as_decimal(target_progress)
    current = calculate_execution_progress(instruction.items)
    if target <= current or target > HUNDRED:
        raise BusinessError(
            "INVALID_TARGET_PROGRESS",
            "目标进度必须大于当前实际进度且不超过 100",
            current_status=instruction.status.value,
        )
    if sum((abs(as_decimal(item.planned_amount)) for item in instruction.items), Decimal("0")) == 0:
        raise BusinessError(
            "ZERO_PLANNED_AMOUNT",
            "总计划金额为 0，不能推进执行",
            current_status=instruction.status.value,
        )

    desired_quantities: list[tuple[TradeInstructionItem, int]] = []
    changed = False
    for item in instruction.items:
        if target == HUNDRED:
            desired_quantity = item.planned_quantity
        else:
            raw = Decimal(item.planned_quantity) * target / HUNDRED
            desired_quantity = int(raw.to_integral_value(rounding=ROUND_DOWN)) // LOT_SIZE * LOT_SIZE
        new_quantity = max(item.executed_quantity, desired_quantity)
        if new_quantity != item.executed_quantity:
            changed = True
        desired_quantities.append((item, new_quantity))

    if not changed:
        raise BusinessError(
            "PROGRESS_ROUNDED_TO_NO_CHANGE",
            "整手取整后没有可推进的数量",
            current_status=instruction.status.value,
        )

    changed_at = ensure_utc(now or utc_now())
    for item, new_quantity in desired_quantities:
        item.executed_quantity = new_quantity
        item.executed_amount = money(item.reference_price * new_quantity)
        if item.executed_quantity == item.planned_quantity:
            item.status = ItemStatus.COMPLETED
        elif item.executed_quantity > 0:
            item.status = ItemStatus.PARTIALLY_EXECUTED
    previous = instruction.status
    completed = all(item.executed_quantity == item.planned_quantity for item in instruction.items)
    instruction.status = InstructionStatus.COMPLETED if completed else InstructionStatus.EXECUTING
    if completed:
        instruction.completed_at = changed_at
    instruction.updated_at = changed_at
    actual = calculate_execution_progress(instruction.items)
    _event(
        instruction,
        EventType.COMPLETED if completed else EventType.EXECUTION_ADVANCED,
        previous,
        instruction.status,
        actor=actor,
        detail={"requested_progress": str(target), "actual_progress": str(actual)},
        created_at=changed_at,
    )
    session.flush()
    return instruction


def mark_instruction_error(
    session: Session,
    instruction_id: str,
    *,
    message: str,
    actor: str = "demo_user",
    now=None,
) -> TradeInstruction:
    instruction = _get_instruction(session, instruction_id)
    if instruction.status not in {InstructionStatus.CONFIRMED, InstructionStatus.EXECUTING}:
        raise BusinessError(
            "INVALID_STATE_TRANSITION",
            "仅已确认或执行中的指令可注入异常",
            current_status=instruction.status.value,
        )
    changed_at = ensure_utc(now or utc_now())
    previous = instruction.status
    instruction.status = InstructionStatus.ERROR
    instruction.error_message = message
    instruction.updated_at = changed_at
    _event(
        instruction,
        EventType.ERROR,
        previous,
        InstructionStatus.ERROR,
        actor=actor,
        detail={"message": message},
        created_at=changed_at,
    )
    session.flush()
    return instruction


def retry_instruction(
    session: Session,
    instruction_id: str,
    *,
    reason: str | None = None,
    actor: str = "demo_user",
    now=None,
) -> TradeInstruction:
    instruction = _get_instruction(session, instruction_id)
    _require_action(instruction, Action.RETRY)
    changed_at = ensure_utc(now or utc_now())
    previous_error_message = instruction.error_message
    previous = instruction.status

    # 当前 MVP 临时规则：缺少真实订单与在途状态时，仅将 ERROR 恢复为 CONFIRMED。
    # 已成交数量和金额是交易事实，重试不得回退。
    instruction.status = InstructionStatus.CONFIRMED
    instruction.error_message = None
    instruction.updated_at = changed_at
    _event(
        instruction,
        EventType.RETRIED,
        previous,
        InstructionStatus.CONFIRMED,
        actor=actor,
        detail=_detail_with_reason(
            reason, previous_error_message=previous_error_message
        ),
        created_at=changed_at,
    )
    session.flush()
    return instruction
