from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class ReasonRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        if not isinstance(value, str):
            return value
        return value.strip() or None


class AdvanceExecutionRequest(BaseModel):
    target_progress: Decimal = Field(gt=0, le=100)


class SignalWeight(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    symbol_name: str = Field(min_length=1, max_length=128)
    target_weight: Decimal = Field(ge=0, le=1)
    reference_price: Decimal = Field(gt=0)


class DemoSignalRequest(BaseModel):
    strategy_id: str
    signal_time: datetime | None = None
    weights: list[SignalWeight] = Field(min_length=1)

    @field_validator("weights")
    @classmethod
    def validate_unique_symbols(cls, weights: list[SignalWeight]) -> list[SignalWeight]:
        symbols = [weight.symbol for weight in weights]
        if len(symbols) != len(set(symbols)):
            raise ValueError("weights 中股票代码不能重复")
        if sum((weight.target_weight for weight in weights), Decimal("0")) > Decimal("1"):
            raise ValueError("目标权重之和不能超过 1")
        return weights


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AccountStrategyConfigRequest(BaseModel):
    config_snapshot: dict = Field(default_factory=dict)
