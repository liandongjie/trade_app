from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Iterable


MONEY_QUANT = Decimal("0.01")
PRICE_QUANT = Decimal("0.0001")
PROGRESS_QUANT = Decimal("0.01")
HUNDRED = Decimal("100")
LOT_SIZE = 100


def as_decimal(value: Decimal | str | int) -> Decimal:
    # 金额全程使用 Decimal，避免 float 的二进制误差进入交易金额。
    return value if isinstance(value, Decimal) else Decimal(str(value))


def money(value: Decimal | str | int) -> Decimal:
    return as_decimal(value).quantize(MONEY_QUANT)


def price(value: Decimal | str | int) -> Decimal:
    return as_decimal(value).quantize(PRICE_QUANT)


def floor_to_lot(quantity: Decimal | int, lot_size: int = LOT_SIZE) -> int:
    # 非最终执行按整手向下取整，不能生成零碎的模拟成交数量。
    raw = int(as_decimal(quantity).to_integral_value(rounding=ROUND_DOWN))
    return raw // lot_size * lot_size


def calculate_execution_progress(items: Iterable[object]) -> Decimal:
    planned = sum((abs(as_decimal(item.planned_amount)) for item in items), Decimal("0"))
    if planned == 0:
        return Decimal("0.00")
    executed = sum((abs(as_decimal(item.executed_amount)) for item in items), Decimal("0"))
    return ((executed / planned) * HUNDRED).quantize(PROGRESS_QUANT)


def calculate_turnover(
    planned_amount: Decimal | str | int,
    target_market_value: Decimal | str | int | None,
) -> Decimal | None:
    if target_market_value is None:
        return None
    target = as_decimal(target_market_value)
    if target <= 0:
        return None
    return ((as_decimal(planned_amount) / target) * HUNDRED).quantize(PROGRESS_QUANT)


def calculate_side_execution_progress(items: Iterable[object], side: str) -> Decimal | None:
    direction_items = [item for item in items if item.side == side]
    planned = sum(
        (max(as_decimal(item.planned_quantity), Decimal("0")) for item in direction_items),
        Decimal("0"),
    )
    if planned == 0:
        return None
    executed = sum(
        (as_decimal(item.executed_quantity) for item in direction_items), Decimal("0")
    )
    progress = (executed / planned) * HUNDRED
    return min(HUNDRED, max(Decimal("0"), progress)).quantize(PROGRESS_QUANT)


@dataclass(frozen=True)
class CalculatedItem:
    symbol: str
    symbol_name: str
    side: str
    planned_quantity: int
    reference_price: Decimal
    planned_amount: Decimal


@dataclass(frozen=True)
class BasketCalculation:
    target_market_value: Decimal
    planned_buy_amount: Decimal
    planned_sell_amount: Decimal
    amount_diff: Decimal
    items: tuple[CalculatedItem, ...]


def calculate_basket(
    *,
    total_assets: Decimal,
    cash_reserve_ratio: Decimal,
    holdings: list[dict],
    constraints: dict,
    weights: list[dict],
) -> BasketCalculation:
    total_assets = money(total_assets)
    reserve = as_decimal(cash_reserve_ratio)
    investable = money(total_assets * (Decimal("1") - reserve))
    max_weight_raw = constraints.get("max_single_symbol_weight")
    max_weight = as_decimal(max_weight_raw) if max_weight_raw is not None else Decimal("1")

    holding_map = {entry["symbol"]: entry for entry in holdings}
    weight_map = {entry["symbol"]: entry for entry in weights}
    symbols = list(weight_map)
    symbols.extend(symbol for symbol in holding_map if symbol not in weight_map)

    items: list[CalculatedItem] = []
    for symbol in symbols:
        weight_entry = weight_map.get(symbol)
        holding = holding_map.get(symbol, {})
        target_weight = min(
            as_decimal(weight_entry["target_weight"]) if weight_entry else Decimal("0"),
            max_weight,
        )
        reference_price = price(
            weight_entry["reference_price"] if weight_entry else holding["reference_price"]
        )
        target_quantity = floor_to_lot((investable * target_weight) / reference_price)
        current_quantity = int(holding.get("quantity", 0))
        delta = target_quantity - current_quantity
        if delta == 0:
            continue
        quantity = abs(delta)
        side = "BUY" if delta > 0 else "SELL"
        items.append(
            CalculatedItem(
                symbol=symbol,
                symbol_name=(weight_entry or holding).get("symbol_name", symbol),
                side=side,
                planned_quantity=quantity,
                reference_price=reference_price,
                planned_amount=money(reference_price * quantity),
            )
        )

    buy = money(sum((item.planned_amount for item in items if item.side == "BUY"), Decimal("0")))
    sell = money(sum((item.planned_amount for item in items if item.side == "SELL"), Decimal("0")))
    return BasketCalculation(
        target_market_value=investable,
        planned_buy_amount=buy,
        planned_sell_amount=sell,
        amount_diff=money(buy - sell),
        items=tuple(items),
    )
