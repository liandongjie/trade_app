from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.domain.calculation import calculate_side_execution_progress
from app.models import InstructionEvent, TradeInstruction
from app.services.instruction_service import confirm_instruction, mark_instruction_error
from app.utils.time import utc_now


def _mark_partial_error(fixed_client, instruction_id: str = "INS-DEMO-ALPHA-2-A-V1") -> str:
    app = fixed_client.app
    with app.state.database.session() as session, session.begin():
        mark_instruction_error(
            session,
            instruction_id,
            message="部分成交后模拟异常",
            now=utc_now(),
        )
    return instruction_id


def test_list_and_detail_return_product_turnover_and_side_progress(fixed_client):
    rows = fixed_client.get("/api/v1/instructions").json()
    row = next(item for item in rows if item["instruction_id"] == "INS-DEMO-ALPHA-2-A-V1")
    detail = fixed_client.get(f"/api/v1/instructions/{row['instruction_id']}").json()

    assert row["product_id"] == "PROD-001"
    assert row["product_name"] == "产品一号"
    assert row["account_id"] == "ACC-A"
    assert row["account_name"] == "产品一号-交易账户A"
    target = Decimal(row["target_market_value"])
    assert Decimal(row["buy_turnover"]) == (
        Decimal(row["planned_buy_amount"]) / target * Decimal("100")
    ).quantize(Decimal("0.01"))
    assert Decimal(row["sell_turnover"]) == (
        Decimal(row["planned_sell_amount"]) / target * Decimal("100")
    ).quantize(Decimal("0.01"))

    for side, field in (
        ("BUY", "buy_execution_progress"),
        ("SELL", "sell_execution_progress"),
    ):
        items = [type("Item", (), item) for item in detail["items"]]
        expected = calculate_side_execution_progress(items, side)
        assert detail[field] == (format(expected, "f") if expected is not None else None)
        assert row[field] == detail[field]
    assert row["updated_at"].endswith("+08:00")
    assert detail["updated_at"] == row["updated_at"]


@pytest.mark.parametrize(
    ("instruction_id", "action"),
    [
        ("INS-DEMO-ALPHA-2-A-V1", "rebuild"),
        ("INS-DEMO-ALPHA-2-B-V1", "rebuild"),
        ("INS-DEMO-DEF-1-C-V1", "confirm"),
    ],
)
def test_illegal_actions_return_409_without_any_change(fixed_client, instruction_id, action):
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/{action}",
        json={"reason": "非法状态操作"},
    )
    assert response.status_code == 409
    assert fixed_client.get(f"/api/v1/instructions/{instruction_id}").json() == before


def test_zero_execution_error_can_rebuild_with_one_business_time(fixed_client):
    instruction_id = "INS-DEMO-DEF-1-A-V1"
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert before["status"] == "ERROR"
    assert "rebuild" in before["allowed_actions"]
    assert all(item["executed_quantity"] == 0 for item in before["items"])

    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/rebuild",
        json={"reason": "异常且未成交，重新生成"},
    )
    assert response.status_code == 200, response.text
    new = fixed_client.get(
        f"/api/v1/instructions/{response.json()['instruction_id']}"
    ).json()
    old = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert old["status"] == "REPLACED"
    assert new["status"] == "PENDING_CONFIRM"
    assert old["updated_at"] == new["updated_at"] == new["generated_at"]
    assert old["events"][-1]["created_at"] == old["updated_at"]
    assert new["events"][-1]["created_at"] == new["updated_at"]


def test_partial_execution_error_hides_and_rejects_rebuild_without_change(fixed_client):
    instruction_id = _mark_partial_error(fixed_client)
    app = fixed_client.app
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert before["status"] == "ERROR"
    assert any(item["executed_quantity"] > 0 for item in before["items"])
    assert before["allowed_actions"] == ["retry", "detail"]
    with app.state.database.session() as session:
        instruction_count = session.scalar(select(func.count()).select_from(TradeInstruction))
        event_count = session.scalar(select(func.count()).select_from(InstructionEvent))

    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/rebuild",
        json={"reason": "错误地尝试重建"},
    )
    assert response.status_code == 409
    assert response.json() == {
        "code": "PARTIAL_EXECUTION_REBUILD_UNSUPPORTED",
        "message": "该异常指令已经发生部分成交，当前版本不支持直接重建，请先重试或人工处理",
        "current_status": "ERROR",
    }
    assert fixed_client.get(f"/api/v1/instructions/{instruction_id}").json() == before
    with app.state.database.session() as session:
        assert session.scalar(select(func.count()).select_from(TradeInstruction)) == instruction_count
        assert session.scalar(select(func.count()).select_from(InstructionEvent)) == event_count


def test_retry_preserves_execution_and_historic_error(fixed_client):
    instruction_id = _mark_partial_error(fixed_client)
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/retry",
        json={"reason": "  下游恢复，继续执行  "},
    )
    assert response.status_code == 200, response.text
    after = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()

    assert after["status"] == "CONFIRMED"
    assert after["error_message"] is None
    assert [
        (item["executed_quantity"], item["executed_amount"]) for item in after["items"]
    ] == [
        (item["executed_quantity"], item["executed_amount"]) for item in before["items"]
    ]
    event = after["events"][-1]
    assert event["event_type"] == "RETRIED"
    assert event["detail"]["request_id"] == response.headers["X-Request-ID"]
    assert {key: value for key, value in event["detail"].items() if key != "request_id"} == {
        "reason": "下游恢复，继续执行",
        "previous_error_message": "部分成交后模拟异常",
    }
    assert event["created_at"] == after["updated_at"]
    assert after["updated_at"] != before["updated_at"]


@pytest.mark.parametrize(
    ("instruction_id", "action"),
    [
        ("INS-DEMO-ALPHA-1-A-V2", "confirm"),
        ("INS-DEMO-ALPHA-1-A-V2", "rebuild"),
        ("INS-DEMO-ALPHA-1-A-V2", "cancel"),
        ("INS-DEMO-DEF-1-A-V1", "retry"),
    ],
)
@pytest.mark.parametrize(
    ("body_kind", "payload"),
    [
        ("none", None),
        ("json", None),
        ("json", {}),
        ("json", {"reason": None}),
        ("json", {"reason": ""}),
        ("json", {"reason": "   "}),
    ],
)
def test_all_trader_actions_allow_missing_or_empty_reason(
    fixed_client, instruction_id, action, body_kind, payload
):
    url = f"/api/v1/instructions/{instruction_id}/{action}"
    response = fixed_client.post(url) if body_kind == "none" else fixed_client.post(url, json=payload)
    assert response.status_code == 200, response.text

    result_id = response.json()["instruction_id"]
    detail = fixed_client.get(f"/api/v1/instructions/{result_id}").json()
    event_detail = dict(detail["events"][-1]["detail"])
    assert event_detail.pop("request_id") == response.headers["X-Request-ID"]
    assert "reason" not in event_detail
    if action in {"confirm", "cancel"}:
        assert event_detail == {}
    elif action == "rebuild":
        assert event_detail == {"rebuild_from_id": instruction_id}
        old = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
        old_event_detail = dict(old["events"][-1]["detail"])
        assert old_event_detail.pop("request_id") == response.headers["X-Request-ID"]
        assert old_event_detail == {"replaced_by_id": result_id}
    else:
        assert event_detail == {"previous_error_message": "模拟下游拒绝"}
    if action == "cancel":
        assert detail["cancel_reason"] is None


@pytest.mark.parametrize(
    ("instruction_id", "action"),
    [
        ("INS-DEMO-ALPHA-1-A-V2", "confirm"),
        ("INS-DEMO-ALPHA-1-A-V2", "rebuild"),
        ("INS-DEMO-ALPHA-1-A-V2", "cancel"),
        ("INS-DEMO-DEF-1-A-V1", "retry"),
    ],
)
def test_all_trader_actions_reject_overlong_reason_without_updating(
    fixed_client, instruction_id, action
):
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/{action}",
        json={"reason": "x" * 501},
    )
    assert response.status_code == 422
    assert fixed_client.get(f"/api/v1/instructions/{instruction_id}").json() == before


def test_confirm_reason_and_success_time_are_auditable(fixed_client):
    instruction_id = "INS-DEMO-ALPHA-1-A-V2"
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    response = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/confirm",
        json={"reason": "  已复核目标和账户  "},
    )
    assert response.status_code == 200
    after = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert after["updated_at"] != before["updated_at"]
    assert after["confirmed_at"] == after["updated_at"]
    assert after["events"][-1]["created_at"] == after["updated_at"]
    assert after["events"][-1]["detail"]["reason"] == "已复核目标和账户"


def test_queries_and_transaction_rollback_do_not_update_instruction(fixed_client):
    instruction_id = "INS-DEMO-ALPHA-1-A-V2"
    before = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    fixed_client.get("/api/v1/instructions")
    fixed_client.get(f"/api/v1/instructions/{instruction_id}")
    assert fixed_client.get(f"/api/v1/instructions/{instruction_id}").json() == before

    app = fixed_client.app
    with pytest.raises(RuntimeError):
        with app.state.database.session() as session, session.begin():
            confirm_instruction(
                session,
                instruction_id,
                reason="本事务随后回滚",
                now=utc_now(),
            )
            raise RuntimeError("force rollback")
    assert fixed_client.get(f"/api/v1/instructions/{instruction_id}").json() == before
