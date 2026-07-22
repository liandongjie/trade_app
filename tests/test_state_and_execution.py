from sqlalchemy import func, select

from app.models import InstructionEvent, TradeInstruction, TradeInstructionItem


def test_confirm_only_pending_and_failure_has_no_event(fixed_client):
    pending_id = "INS-DEMO-ALPHA-1-A-V2"
    response = fixed_client.post(
        f"/api/v1/instructions/{pending_id}/confirm", json={"reason": "确认执行"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "CONFIRMED"

    app = fixed_client.app
    with app.state.database.session() as session:
        before = session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == pending_id)
        )
    response = fixed_client.post(
        f"/api/v1/instructions/{pending_id}/confirm", json={"reason": "重复确认"}
    )
    assert response.status_code == 409
    with app.state.database.session() as session:
        after = session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == pending_id)
        )
    assert after == before


def test_cancel_unexecuted_instruction_marks_all_items(fixed_client):
    instruction_id = "INS-DEMO-ALPHA-1-A-V2"
    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/cancel", json={"reason": "不再执行"}
    )
    assert response.status_code == 200
    detail = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert detail["status"] == "CANCELED"
    assert detail["cancel_reason"] == "不再执行"
    assert {item["status"] for item in detail["items"]} == {"CANCELED"}
    assert detail["events"][-1]["detail"]["reason"] == "不再执行"


def test_partial_cancel_never_rolls_back_execution(fixed_client):
    instruction_id = "INS-DEMO-DEF-1-B-V1"
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert before["status"] == "PARTIALLY_CANCELED"
    assert any(item["executed_quantity"] > 0 for item in before["items"])
    for item in before["items"]:
        assert item["remaining_quantity"] == item["planned_quantity"] - item["executed_quantity"]
        if item["executed_quantity"] > 0 and item["remaining_quantity"] > 0:
            assert item["status"] == "PARTIALLY_CANCELED"

    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/advance-execution",
        json={"target_progress": "100"},
    )
    assert response.status_code == 409
    after = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert [(item["executed_quantity"], item["executed_amount"]) for item in after["items"]] == [
        (item["executed_quantity"], item["executed_amount"]) for item in before["items"]
    ]


def test_execution_progress_is_monotonic_and_100_completes_all(fixed_client):
    instruction_id = "INS-DEMO-ALPHA-1-B-V1"
    first = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/advance-execution",
        json={"target_progress": "50"},
    )
    assert first.status_code == 200
    progress = first.json()["execution_progress"]
    assert float(progress) > 0

    app = fixed_client.app
    with app.state.database.session() as session:
        quantities = list(
            session.scalars(
                select(TradeInstructionItem.executed_quantity).where(
                    TradeInstructionItem.instruction_id == instruction_id
                )
            )
        )
        event_count = session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == instruction_id)
        )
    lower = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/advance-execution",
        json={"target_progress": "10"},
    )
    assert lower.status_code == 409
    with app.state.database.session() as session:
        assert list(
            session.scalars(
                select(TradeInstructionItem.executed_quantity).where(
                    TradeInstructionItem.instruction_id == instruction_id
                )
            )
        ) == quantities
        assert session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == instruction_id)
        ) == event_count

    completed = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/advance-execution",
        json={"target_progress": "100"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"
    detail = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert detail["execution_progress"] == "100.00"
    assert all(item["executed_quantity"] == item["planned_quantity"] for item in detail["items"])
    assert all(item["executed_amount"] == item["planned_amount"] for item in detail["items"])
    assert all(item["status"] == "COMPLETED" for item in detail["items"])


def test_fixed_scenario_contains_complete_event_history(fixed_client):
    expected = {
        "GENERATED",
        "CONFIRMED",
        "REBUILT",
        "CANCELED",
        "EXECUTION_ADVANCED",
        "COMPLETED",
        "ERROR",
    }
    app = fixed_client.app
    with app.state.database.session() as session:
        actual = {event.value for event in session.scalars(select(InstructionEvent.event_type))}
    assert expected <= actual
