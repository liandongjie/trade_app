from app.domain.calculation import calculate_execution_progress
from app.domain.state_machine import allowed_actions
from app.models import Strategy, StrategySignal, TradeAccount, TradeInstruction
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
        "created_at": to_business_iso(signal.created_at, timezone_name),
    }


def serialize_instruction(
    instruction: TradeInstruction, timezone_name: str, demo_mode: bool
) -> dict:
    return {
        "instruction_id": instruction.instruction_id,
        "strategy_id": instruction.strategy_id,
        "strategy_name": instruction.strategy.name,
        "signal_id": instruction.signal_id,
        "signal_time": to_business_iso(instruction.signal.signal_time, timezone_name),
        "account_id": instruction.account_id,
        "account_name": instruction.account.name,
        "version": instruction.version,
        "rebuild_from_id": instruction.rebuild_from_id,
        "replaced_by_id": instruction.replaced_by_id,
        "target_market_value": decimal_string(instruction.target_market_value),
        "planned_buy_amount": decimal_string(instruction.planned_buy_amount),
        "planned_sell_amount": decimal_string(instruction.planned_sell_amount),
        "amount_diff": decimal_string(instruction.amount_diff),
        "status": instruction.status.value,
        "execution_progress": decimal_string(calculate_execution_progress(instruction.items)),
        "generated_at": to_business_iso(instruction.generated_at, timezone_name),
        "confirmed_at": to_business_iso(instruction.confirmed_at, timezone_name),
        "completed_at": to_business_iso(instruction.completed_at, timezone_name),
        "cancel_reason": instruction.cancel_reason,
        "error_message": instruction.error_message,
        "allowed_actions": allowed_actions(instruction.status, demo_mode=demo_mode),
    }


def serialize_detail(
    instruction: TradeInstruction,
    versions: list[TradeInstruction],
    timezone_name: str,
    demo_mode: bool,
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

