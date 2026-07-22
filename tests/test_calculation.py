from decimal import Decimal
from types import SimpleNamespace

from app.domain.calculation import (
    calculate_execution_progress,
    calculate_side_execution_progress,
    calculate_turnover,
    floor_to_lot,
)


def test_progress_uses_absolute_amounts_and_zero_total_is_explicit():
    items = [
        SimpleNamespace(planned_amount=Decimal("100.00"), executed_amount=Decimal("25.00")),
        SimpleNamespace(planned_amount=Decimal("-300.00"), executed_amount=Decimal("75.00")),
    ]
    assert calculate_execution_progress(items) == Decimal("25.00")
    assert calculate_execution_progress([]) == Decimal("0.00")
    assert floor_to_lot(Decimal("999.99")) == 900


def test_buy_and_sell_turnover_use_decimal_and_handle_invalid_targets():
    assert calculate_turnover(Decimal("2245"), Decimal("10000")) == Decimal("22.45")
    assert calculate_turnover(Decimal("2431"), Decimal("10000")) == Decimal("24.31")
    assert calculate_turnover(Decimal("0"), Decimal("10000")) == Decimal("0.00")
    assert calculate_turnover(Decimal("100"), Decimal("0")) is None
    assert calculate_turnover(Decimal("100"), Decimal("-1")) is None
    assert calculate_turnover(Decimal("100"), None) is None


def test_side_execution_progress_uses_quantities_and_missing_side_is_null():
    items = [
        SimpleNamespace(side="BUY", planned_quantity=1000, executed_quantity=700),
        SimpleNamespace(side="BUY", planned_quantity=500, executed_quantity=350),
        SimpleNamespace(side="SELL", planned_quantity=2000, executed_quantity=800),
    ]
    assert calculate_side_execution_progress(items, "BUY") == Decimal("70.00")
    assert calculate_side_execution_progress(items, "SELL") == Decimal("40.00")
    assert calculate_side_execution_progress(items, "OTHER") is None


def test_side_execution_progress_zero_complete_and_clamped():
    assert calculate_side_execution_progress(
        [SimpleNamespace(side="BUY", planned_quantity=100, executed_quantity=0)], "BUY"
    ) == Decimal("0.00")
    assert calculate_side_execution_progress(
        [SimpleNamespace(side="BUY", planned_quantity=100, executed_quantity=100)], "BUY"
    ) == Decimal("100.00")
    assert calculate_side_execution_progress(
        [SimpleNamespace(side="BUY", planned_quantity=100, executed_quantity=120)], "BUY"
    ) == Decimal("100.00")
    assert calculate_side_execution_progress(
        [SimpleNamespace(side="BUY", planned_quantity=100, executed_quantity=-10)], "BUY"
    ) == Decimal("0.00")
