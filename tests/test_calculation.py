from decimal import Decimal
from types import SimpleNamespace

from app.domain.calculation import calculate_execution_progress, floor_to_lot


def test_progress_uses_absolute_amounts_and_zero_total_is_explicit():
    items = [
        SimpleNamespace(planned_amount=Decimal("100.00"), executed_amount=Decimal("25.00")),
        SimpleNamespace(planned_amount=Decimal("-300.00"), executed_amount=Decimal("75.00")),
    ]
    assert calculate_execution_progress(items) == Decimal("25.00")
    assert calculate_execution_progress([]) == Decimal("0.00")
    assert floor_to_lot(Decimal("999.99")) == 900

