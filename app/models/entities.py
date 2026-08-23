from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.demo_scenario import DemoScenarioStep
from app.domain.generation import GenerationAttemptStatus
from app.domain.roles import Role
from app.domain.signal_lifecycle import SignalStatus
from app.domain.state_machine import EventType, InstructionStatus, ItemStatus
from app.models.base import Base
from app.utils.time import utc_now


class DemoScenarioState(Base):
    __tablename__ = "demo_scenario_states"

    scenario_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    current_step: Mapped[DemoScenarioStep] = mapped_column(
        Enum(DemoScenarioStep, native_enum=False, length=32), nullable=False
    )
    scenario_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scenario_version: Mapped[int] = mapped_column(Integer, nullable=False)
    row_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    cancel_request_id: Mapped[str | None] = mapped_column(String(128))
    cancel_actor_id: Mapped[str | None] = mapped_column(String(128))
    rebuild_request_id: Mapped[str | None] = mapped_column(String(128))
    rebuild_actor_id: Mapped[str | None] = mapped_column(String(128))
    rebuild_reason: Mapped[str | None] = mapped_column(String(64))
    real_v1_instruction_id: Mapped[str | None] = mapped_column(String(64))
    real_v2_instruction_id: Mapped[str | None] = mapped_column(String(64))
    real_attempt_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class StrategySignal(Base):
    __tablename__ = "strategy_signals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategies.id"), index=True)
    signal_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    weights_snapshot: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    status: Mapped[SignalStatus] = mapped_column(
        Enum(SignalStatus, native_enum=False, length=32),
        nullable=False,
        default=SignalStatus.AVAILABLE,
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    strategy: Mapped[Strategy] = relationship(lazy="joined")


class TradeAccount(Base):
    __tablename__ = "trade_accounts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    product_id: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name: Mapped[str] = mapped_column(String(128), nullable=False)
    total_assets: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    cash_reserve_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    holdings_snapshot: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    constraints_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class StrategyAccountBinding(Base):
    __tablename__ = "strategy_account_bindings"
    __table_args__ = (UniqueConstraint("strategy_id", "account_id", name="uq_strategy_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategies.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("trade_accounts.id"), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    strategy: Mapped[Strategy] = relationship(lazy="joined")
    account: Mapped[TradeAccount] = relationship(lazy="joined")


class TradeInstruction(Base):
    __tablename__ = "trade_instructions"
    __table_args__ = (
        UniqueConstraint("signal_id", "account_id", "version", name="uq_instruction_version"),
        UniqueConstraint("rebuild_from_id", name="uq_instruction_rebuild_from"),
    )

    instruction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategies.id"), index=True)
    signal_id: Mapped[str] = mapped_column(ForeignKey("strategy_signals.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("trade_accounts.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    rebuild_from_id: Mapped[str | None] = mapped_column(
        ForeignKey("trade_instructions.instruction_id"), nullable=True
    )
    replaced_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("trade_instructions.instruction_id"), nullable=True
    )
    generation_context: Mapped[dict] = mapped_column(JSON, nullable=False)
    target_market_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    planned_buy_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    planned_sell_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    amount_diff: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[InstructionStatus] = mapped_column(
        Enum(InstructionStatus, native_enum=False, length=32), nullable=False, index=True
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)

    strategy: Mapped[Strategy] = relationship(lazy="joined")
    signal: Mapped[StrategySignal] = relationship(lazy="joined")
    account: Mapped[TradeAccount] = relationship(lazy="joined")
    items: Mapped[list["TradeInstructionItem"]] = relationship(
        back_populates="instruction", cascade="all, delete-orphan", lazy="selectin"
    )
    events: Mapped[list["InstructionEvent"]] = relationship(
        back_populates="instruction", cascade="all, delete-orphan", lazy="selectin"
    )


class TradeInstructionItem(Base):
    __tablename__ = "trade_instruction_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instruction_id: Mapped[str] = mapped_column(
        ForeignKey("trade_instructions.instruction_id"), index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(128), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    planned_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    executed_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reference_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    planned_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    executed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    status: Mapped[ItemStatus] = mapped_column(
        Enum(ItemStatus, native_enum=False, length=32), nullable=False
    )

    instruction: Mapped[TradeInstruction] = relationship(back_populates="items")


class InstructionEvent(Base):
    __tablename__ = "instruction_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instruction_id: Mapped[str] = mapped_column(
        ForeignKey("trade_instructions.instruction_id"), index=True
    )
    event_type: Mapped[EventType] = mapped_column(
        Enum(EventType, native_enum=False, length=32), nullable=False
    )
    from_status: Mapped[InstructionStatus | None] = mapped_column(
        Enum(InstructionStatus, native_enum=False, length=32)
    )
    to_status: Mapped[InstructionStatus] = mapped_column(
        Enum(InstructionStatus, native_enum=False, length=32), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    instruction: Mapped[TradeInstruction] = relationship(back_populates="events")



class User(Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=16), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class AccountStrategyConfig(Base):
    __tablename__ = "account_strategy_configs"
    __table_args__ = (
        UniqueConstraint("account_id", "strategy_id", name="uq_account_strategy_config"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("trade_accounts.id"), index=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategies.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    config_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    account: Mapped[TradeAccount] = relationship(lazy="joined")
    strategy: Mapped[Strategy] = relationship(lazy="joined")


class AccountStrategyConfigEvent(Base):
    __tablename__ = "account_strategy_config_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("account_strategy_configs.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class BasketGenerationAttempt(Base):
    __tablename__ = "basket_generation_attempts"
    __table_args__ = (
        UniqueConstraint("request_id", name="uq_generation_attempt_request_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategies.id"), index=True)
    signal_id: Mapped[str] = mapped_column(ForeignKey("strategy_signals.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("trade_accounts.id"), index=True)
    config_version: Mapped[int | None] = mapped_column(Integer)
    input_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[GenerationAttemptStatus] = mapped_column(
        Enum(GenerationAttemptStatus, native_enum=False, length=16),
        nullable=False,
        index=True,
    )
    instruction_id: Mapped[str | None] = mapped_column(
        ForeignKey("trade_instructions.instruction_id"), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    instruction: Mapped[TradeInstruction | None] = relationship(lazy="joined")
