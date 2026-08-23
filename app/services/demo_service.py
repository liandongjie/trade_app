from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.domain.signal_lifecycle import SignalStatus
from app.domain.state_machine import InstructionStatus
from app.models import (
    AccountStrategyConfig,
    AccountStrategyConfigEvent,
    BasketGenerationAttempt,
    InstructionEvent,
    Strategy,
    StrategyAccountBinding,
    StrategySignal,
    TradeAccount,
    TradeInstruction,
    TradeInstructionItem,
)
from app.services.auth_service import seed_demo_users
from app.services.errors import BusinessError
from app.services.instruction_service import (
    advance_execution,
    cancel_instruction,
    confirm_instruction,
    generate_instructions_for_signal,
    mark_instruction_error,
    rebuild_instruction,
)
from app.utils.time import business_day_utc_range, ensure_utc, utc_now


def reset_demo_data(session: Session) -> None:
    session.execute(delete(AccountStrategyConfigEvent))
    session.execute(delete(AccountStrategyConfig))
    session.execute(delete(BasketGenerationAttempt))
    session.execute(delete(InstructionEvent))
    session.execute(delete(TradeInstructionItem))
    session.execute(
        update(TradeInstruction).values(rebuild_from_id=None, replaced_by_id=None)
    )
    session.execute(delete(TradeInstruction))
    session.execute(delete(StrategySignal))
    session.execute(delete(StrategyAccountBinding))
    session.execute(delete(TradeAccount))
    session.execute(delete(Strategy))
    session.flush()


def create_demo_signal(
    session: Session,
    *,
    strategy_id: str,
    signal_time,
    weights: list[dict],
    actor: str = "demo_user",
) -> tuple[StrategySignal, list[TradeInstruction]]:
    strategy = session.get(Strategy, strategy_id)
    if strategy is None or not strategy.enabled:
        raise BusinessError("STRATEGY_NOT_FOUND", "策略不存在或未启用", http_status=404)
    created_at = utc_now()
    signal = StrategySignal(
        id=f"SIG-{uuid4()}",
        strategy_id=strategy_id,
        signal_time=ensure_utc(signal_time or created_at),
        weights_snapshot=weights,
        status=SignalStatus.AVAILABLE,
        error_message=None,
        available_at=created_at,
        created_at=created_at,
        updated_at=created_at,
    )
    session.add(signal)
    session.flush()
    instructions = generate_instructions_for_signal(session, signal, actor=actor)
    return signal, instructions


def _demo_instruction_id(signal_id: str, account_id: str, version: int) -> str:
    return f"INS-DEMO-{signal_id.removeprefix('SIG-')}-{account_id.removeprefix('ACC-')}-V{version}"


def load_fixed_scenario(session: Session, timezone_name: str, *, actor: str = "demo_user") -> dict:
    # 固定场景以整库替换保证幂等；该破坏性能力只会暴露在 DEMO_MODE 下。
    reset_demo_data(session)
    seed_demo_users(session)
    start, _ = business_day_utc_range(timezone_name)

    strategies = [
        Strategy(id="STRAT-ALPHA", name="沪深增强策略", enabled=True, created_at=start),
        Strategy(id="STRAT-DEF", name="低波防御策略", enabled=True, created_at=start),
    ]
    accounts = [
        TradeAccount(
            id="ACC-A",
            name="产品一号-交易账户A",
            product_id="PROD-001",
            product_name="产品一号",
            total_assets=Decimal("10000000.00"),
            cash_reserve_ratio=Decimal("0.050000"),
            holdings_snapshot=[
                {"symbol": "600000", "symbol_name": "浦发银行", "quantity": 100000, "reference_price": "10.0000"},
                {"symbol": "000001", "symbol_name": "平安银行", "quantity": 20000, "reference_price": "12.0000"},
            ],
            constraints_snapshot={"max_single_symbol_weight": "0.300000"},
            enabled=True,
            created_at=start,
        ),
        TradeAccount(
            id="ACC-B",
            name="产品一号-交易账户B",
            product_id="PROD-001",
            product_name="产品一号",
            total_assets=Decimal("6000000.00"),
            cash_reserve_ratio=Decimal("0.100000"),
            holdings_snapshot=[
                {"symbol": "600000", "symbol_name": "浦发银行", "quantity": 50000, "reference_price": "10.0000"},
                {"symbol": "600519", "symbol_name": "贵州茅台", "quantity": 500, "reference_price": "1500.0000"},
            ],
            constraints_snapshot={"max_single_symbol_weight": "0.250000"},
            enabled=True,
            created_at=start,
        ),
        TradeAccount(
            id="ACC-C",
            name="产品二号-交易账户C",
            product_id="PROD-002",
            product_name="产品二号",
            total_assets=Decimal("20000000.00"),
            cash_reserve_ratio=Decimal("0.150000"),
            holdings_snapshot=[
                {"symbol": "000001", "symbol_name": "平安银行", "quantity": 250000, "reference_price": "12.0000"}
            ],
            constraints_snapshot={"max_single_symbol_weight": "0.200000"},
            enabled=True,
            created_at=start,
        ),
    ]
    session.add_all(strategies + accounts)
    session.flush()
    bindings = [
        StrategyAccountBinding(strategy_id="STRAT-ALPHA", account_id="ACC-A", enabled=True, created_at=start),
        StrategyAccountBinding(strategy_id="STRAT-ALPHA", account_id="ACC-B", enabled=True, created_at=start),
        StrategyAccountBinding(strategy_id="STRAT-ALPHA", account_id="ACC-C", enabled=False, created_at=start),
        StrategyAccountBinding(strategy_id="STRAT-DEF", account_id="ACC-A", enabled=True, created_at=start),
        StrategyAccountBinding(strategy_id="STRAT-DEF", account_id="ACC-B", enabled=True, created_at=start),
        StrategyAccountBinding(strategy_id="STRAT-DEF", account_id="ACC-C", enabled=True, created_at=start),
    ]
    session.add_all(bindings)
    session.flush()

    alpha_weights_1 = [
        {"symbol": "600000", "symbol_name": "浦发银行", "target_weight": "0.250000", "reference_price": "10.0000"},
        {"symbol": "000001", "symbol_name": "平安银行", "target_weight": "0.200000", "reference_price": "12.0000"},
        {"symbol": "600519", "symbol_name": "贵州茅台", "target_weight": "0.100000", "reference_price": "1500.0000"},
    ]
    alpha_weights_2 = [
        {"symbol": "600000", "symbol_name": "浦发银行", "target_weight": "0.150000", "reference_price": "10.2000"},
        {"symbol": "000001", "symbol_name": "平安银行", "target_weight": "0.300000", "reference_price": "12.1000"},
    ]
    defensive_weights = [
        {"symbol": "600000", "symbol_name": "浦发银行", "target_weight": "0.180000", "reference_price": "10.0000"},
        {"symbol": "000001", "symbol_name": "平安银行", "target_weight": "0.180000", "reference_price": "12.0000"},
        {"symbol": "600519", "symbol_name": "贵州茅台", "target_weight": "0.080000", "reference_price": "1500.0000"},
    ]
    signals = []
    for signal_id, strategy_id, signal_at, weights in (
        ("SIG-ALPHA-1", "STRAT-ALPHA", start + timedelta(hours=9, minutes=31), alpha_weights_1),
        ("SIG-ALPHA-2", "STRAT-ALPHA", start + timedelta(hours=10, minutes=15), alpha_weights_2),
        ("SIG-DEF-1", "STRAT-DEF", start + timedelta(hours=11), defensive_weights),
    ):
        signals.append(
            StrategySignal(
                id=signal_id,
                strategy_id=strategy_id,
                signal_time=signal_at,
                weights_snapshot=weights,
                status=SignalStatus.AVAILABLE,
                error_message=None,
                available_at=signal_at,
                created_at=signal_at,
                updated_at=signal_at,
            )
        )
    session.add_all(signals)
    session.flush()
    created: dict[tuple[str, str], TradeInstruction] = {}
    for signal in signals:
        for instruction in generate_instructions_for_signal(
            session,
            signal,
            generated_at=signal.signal_time + timedelta(minutes=1),
            id_factory=_demo_instruction_id,
            actor=actor,
        ):
            created[(signal.id, instruction.account_id)] = instruction

    account_a = session.get(TradeAccount, "ACC-A")
    account_a.total_assets = Decimal("12500000.00")
    account_a.cash_reserve_ratio = Decimal("0.080000")
    account_a.holdings_snapshot = [
        {"symbol": "600000", "symbol_name": "浦发银行", "quantity": 180000, "reference_price": "10.0000"},
        {"symbol": "000001", "symbol_name": "平安银行", "quantity": 50000, "reference_price": "12.0000"},
    ]
    rebuilt = rebuild_instruction(
        session,
        created[("SIG-ALPHA-1", "ACC-A")].instruction_id,
        reason="账户资金和持仓快照更新",
        now=start + timedelta(hours=9, minutes=40),
        id_factory=_demo_instruction_id,
        actor=actor,
    )

    confirmed = created[("SIG-ALPHA-1", "ACC-B")]
    confirm_instruction(
        session,
        confirmed.instruction_id,
        reason="固定场景确认指令",
        now=start + timedelta(hours=9, minutes=42),
    )

    executing = created[("SIG-ALPHA-2", "ACC-A")]
    confirm_instruction(
        session,
        executing.instruction_id,
        reason="固定场景开始执行",
        now=start + timedelta(hours=10, minutes=18),
    )
    advance_execution(session, executing.instruction_id, target_progress=Decimal("40"), now=start + timedelta(hours=10, minutes=25))

    completed = created[("SIG-ALPHA-2", "ACC-B")]
    confirm_instruction(
        session,
        completed.instruction_id,
        reason="固定场景完成前确认",
        now=start + timedelta(hours=10, minutes=18),
    )
    advance_execution(session, completed.instruction_id, target_progress=Decimal("100"), now=start + timedelta(hours=10, minutes=30))

    failed = created[("SIG-DEF-1", "ACC-A")]
    confirm_instruction(
        session,
        failed.instruction_id,
        reason="固定场景异常前确认",
        now=start + timedelta(hours=11, minutes=3),
    )
    mark_instruction_error(session, failed.instruction_id, message="模拟下游拒绝", now=start + timedelta(hours=11, minutes=5))

    partial = created[("SIG-DEF-1", "ACC-B")]
    confirm_instruction(
        session,
        partial.instruction_id,
        reason="固定场景部分成交前确认",
        now=start + timedelta(hours=11, minutes=3),
    )
    advance_execution(session, partial.instruction_id, target_progress=Decimal("40"), now=start + timedelta(hours=11, minutes=8))
    cancel_instruction(session, partial.instruction_id, reason="演示部分成交后取消", now=start + timedelta(hours=11, minutes=10))

    canceled = created[("SIG-DEF-1", "ACC-C")]
    cancel_instruction(session, canceled.instruction_id, reason="演示未执行取消", now=start + timedelta(hours=11, minutes=4))
    session.flush()

    status_counts: dict[str, int] = {}
    for instruction in list(session.query(TradeInstruction).all()):
        status_counts[instruction.status.value] = status_counts.get(instruction.status.value, 0) + 1
    return {
        "strategies": len(strategies),
        "accounts": len(accounts),
        "bindings": len(bindings),
        "signals": len(signals),
        "instructions": sum(status_counts.values()),
        "status_counts": status_counts,
        "rebuild_chain": [created[("SIG-ALPHA-1", "ACC-A")].instruction_id, rebuilt.instruction_id],
    }
