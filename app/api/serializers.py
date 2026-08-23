from app.domain.calculation import (
    calculate_execution_progress,
    calculate_side_execution_progress,
    calculate_turnover,
)
from app.domain.state_machine import allowed_actions
from app.models import (
    AccountStrategyConfig,
    AccountStrategyConfigEvent,
    BasketGenerationAttempt,
    Strategy,
    StrategySignal,
    TradeAccount,
    TradeInstruction,
)
from app.utils.time import to_business_iso


def decimal_string(value) -> str:
    return format(value, "f")


def serialize_strategy(strategy: Strategy, timezone_name: str) -> dict:
    return {
        "id": strategy.id,
        "name": strategy.name,
        "enabled": strategy.enabled,
        "created_at": to_business_iso(strategy.created_at, timezone_name),
    }


def serialize_account(account: TradeAccount, timezone_name: str) -> dict:
    return {
        "id": account.id,
        "name": account.name,
        "account_id": account.id,
        "account_name": account.name,
        "product_id": account.product_id,
        "product_name": account.product_name,
        "total_assets": decimal_string(account.total_assets),
        "cash_reserve_ratio": decimal_string(account.cash_reserve_ratio),
        "holdings": account.holdings_snapshot,
        "constraints": account.constraints_snapshot,
        "enabled": account.enabled,
        "created_at": to_business_iso(account.created_at, timezone_name),
    }


def serialize_signal(signal: StrategySignal, timezone_name: str) -> dict:
    return {
        "id": signal.id,
        "strategy_id": signal.strategy_id,
        "strategy_name": signal.strategy.name,
        "signal_time": to_business_iso(signal.signal_time, timezone_name),
        "weights": signal.weights_snapshot,
        "status": signal.status.value,
        "error_message": signal.error_message,
        "available_at": to_business_iso(signal.available_at, timezone_name),
        "created_at": to_business_iso(signal.created_at, timezone_name),
        "updated_at": to_business_iso(signal.updated_at, timezone_name),
    }


def serialize_instruction(
    instruction: TradeInstruction, timezone_name: str, demo_mode: bool
) -> dict:
    buy_turnover = calculate_turnover(
        instruction.planned_buy_amount, instruction.target_market_value
    )
    sell_turnover = calculate_turnover(
        instruction.planned_sell_amount, instruction.target_market_value
    )
    buy_progress = calculate_side_execution_progress(instruction.items, "BUY")
    sell_progress = calculate_side_execution_progress(instruction.items, "SELL")
    return {
        "instruction_id": instruction.instruction_id,
        "strategy_id": instruction.strategy_id,
        "strategy_name": instruction.strategy.name,
        "signal_id": instruction.signal_id,
        "signal_time": to_business_iso(instruction.signal.signal_time, timezone_name),
        "account_id": instruction.account_id,
        "account_name": instruction.account.name,
        "product_id": instruction.account.product_id,
        "product_name": instruction.account.product_name,
        "version": instruction.version,
        "rebuild_from_id": instruction.rebuild_from_id,
        "replaced_by_id": instruction.replaced_by_id,
        "target_market_value": decimal_string(instruction.target_market_value),
        "planned_buy_amount": decimal_string(instruction.planned_buy_amount),
        "planned_sell_amount": decimal_string(instruction.planned_sell_amount),
        "buy_turnover": decimal_string(buy_turnover) if buy_turnover is not None else None,
        "sell_turnover": decimal_string(sell_turnover) if sell_turnover is not None else None,
        "amount_diff": decimal_string(instruction.amount_diff),
        "status": instruction.status.value,
        "execution_progress": decimal_string(calculate_execution_progress(instruction.items)),
        "buy_execution_progress": (
            decimal_string(buy_progress) if buy_progress is not None else None
        ),
        "sell_execution_progress": (
            decimal_string(sell_progress) if sell_progress is not None else None
        ),
        "generated_at": to_business_iso(instruction.generated_at, timezone_name),
        "updated_at": to_business_iso(instruction.updated_at, timezone_name),
        "confirmed_at": to_business_iso(instruction.confirmed_at, timezone_name),
        "completed_at": to_business_iso(instruction.completed_at, timezone_name),
        "cancel_reason": instruction.cancel_reason,
        "error_message": instruction.error_message,
        "allowed_actions": allowed_actions(
            instruction.status,
            demo_mode=demo_mode,
            has_execution=any(item.executed_quantity > 0 for item in instruction.items),
        ),
    }


def serialize_detail(
    instruction: TradeInstruction,
    versions: list[TradeInstruction],
    timezone_name: str,
    demo_mode: bool,
    attempt: BasketGenerationAttempt | None = None,
) -> dict:
    result = serialize_instruction(instruction, timezone_name, demo_mode)
    result["generation_context"] = instruction.generation_context
    result["items"] = [
        {
            "id": item.id,
            "symbol": item.symbol,
            "symbol_name": item.symbol_name,
            "side": item.side,
            "planned_quantity": item.planned_quantity,
            "executed_quantity": item.executed_quantity,
            "remaining_quantity": item.planned_quantity - item.executed_quantity,
            "reference_price": decimal_string(item.reference_price),
            "planned_amount": decimal_string(item.planned_amount),
            "executed_amount": decimal_string(item.executed_amount),
            "status": item.status.value,
        }
        for item in sorted(instruction.items, key=lambda entry: entry.id)
    ]
    result["events"] = [
        {
            "id": event.id,
            "event_type": event.event_type.value,
            "from_status": event.from_status.value if event.from_status else None,
            "to_status": event.to_status.value,
            "actor": event.actor,
            "detail": event.detail,
            "created_at": to_business_iso(event.created_at, timezone_name),
        }
        for event in sorted(instruction.events, key=lambda entry: entry.id)
    ]
    result["generation_attempt"] = serialize_attempt(attempt, timezone_name)
    result["version_chain"] = [
        {
            "instruction_id": version.instruction_id,
            "version": version.version,
            "status": version.status.value,
            "rebuild_from_id": version.rebuild_from_id,
            "replaced_by_id": version.replaced_by_id,
        }
        for version in versions
    ]
    return result


def serialize_config(config: AccountStrategyConfig, timezone_name: str) -> dict:
    return {
        "id": config.id,
        "account_id": config.account_id,
        "account_name": config.account.name,
        "strategy_id": config.strategy_id,
        "strategy_name": config.strategy.name,
        "version": config.version,
        "config_snapshot": config.config_snapshot,
        "enabled": config.enabled,
        "created_by": config.created_by,
        "updated_by": config.updated_by,
        "created_at": to_business_iso(config.created_at, timezone_name),
        "updated_at": to_business_iso(config.updated_at, timezone_name),
    }


def serialize_config_event(
    event: AccountStrategyConfigEvent, timezone_name: str
) -> dict:
    return {
        "id": event.id,
        "action": event.action,
        "version": event.version,
        "actor": event.actor,
        "detail": event.detail,
        "created_at": to_business_iso(event.created_at, timezone_name),
    }


def serialize_attempt(attempt: BasketGenerationAttempt | None, timezone_name: str) -> dict | None:
    if attempt is None:
        return None
    return {
        "id": attempt.id,
        "request_id": attempt.request_id,
        "status": attempt.status.value,
        "config_version": attempt.config_version,
        "instruction_id": attempt.instruction_id,
        "error_message": attempt.error_message,
        "actor": attempt.actor,
        "created_at": to_business_iso(attempt.created_at, timezone_name),
        "updated_at": to_business_iso(attempt.updated_at, timezone_name),
    }
