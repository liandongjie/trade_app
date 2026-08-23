from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.domain.demo_scenario import DemoScenarioStep
from app.models import (
    BasketGenerationAttempt,
    DemoScenarioState,
    InstructionEvent,
    StrategySignal,
    TradeInstruction,
)
from app.services import demo_rebuild_scenario_service as service
from tests.helpers import authorize
from app.services.errors import BusinessError


BASE = "/api/v1/demo/scenarios/DEMO-REBUILD-001"
CANCEL_REQUEST = {"request_id": "REQ-CANCEL-001", "actor_id": "demo_trader"}
REBUILD_REQUEST = {
    "request_id": "REQ-REBUILD-001",
    "actor_id": "demo_trader",
    "reason": "NEW_SIGNAL",
}
EXPECTED_KEYS = {
    "scenario_id",
    "scenario_step",
    "scenario_time",
    "scenario_version",
    "strategy",
    "account",
    "latest_signal",
    "latest_available_signal",
    "current_basket",
    "order_guard",
    "account_snapshot",
    "config_snapshot",
    "generation",
    "rebuild_readiness",
    "behavior_logs",
}


def reset(client: TestClient) -> dict:
    response = client.post(f"{BASE}/reset")
    assert response.status_code == 200, response.text
    return response.json()


def run_to_account_refreshed(client: TestClient) -> dict:
    client.post(f"{BASE}/publish-v2")
    client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST)
    client.post(f"{BASE}/advance-cancellation")
    client.post(f"{BASE}/advance-cancellation")
    response = client.post(f"{BASE}/refresh-account")
    assert response.status_code == 200, response.text
    return response.json()


def test_reset_is_deterministic_get_is_read_only_and_schema_is_fixed(client):
    assert client.get(BASE).status_code == 404
    first = reset(client)
    second = reset(client)
    assert first == second
    assert set(first) == EXPECTED_KEYS
    assert first["scenario_step"] == "V1_BASKET_EXECUTING"
    assert first["scenario_time"] == "2026-07-30T10:14:30+08:00"
    assert first["scenario_version"] == 1
    assert first["latest_signal"]["signal_id"] == "SIG-DEMO-REAL-V1"
    assert first["current_basket"] == {
        "basket_id": "INS-DEMO-REAL-V1",
        "used_signal_id": "SIG-DEMO-REAL-V1",
        "trigger_type": "AUTO_SIGNAL",
        "generation_attempt_id": "ATT-DEMO-AUTO-V1",
        "generated_at": "2026-07-30T09:20:02+08:00",
        "execution_started_at": "2026-07-30T09:31:00+08:00",
        "status": "EXECUTING",
        "has_fills": True,
        "submission_stopped": False,
    }
    assert first["order_guard"] == {
        "reported_count": 4,
        "pending_cancel_count": 0,
        "canceled_count": 0,
        "cancel_failed_count": 0,
        "submission_stopped": False,
    }
    assert len(first["behavior_logs"]) == 2

    with client.app.state.database.session() as session:
        before = session.get(DemoScenarioState, service.SCENARIO_ID)
        before_values = (before.scenario_version, before.row_revision, before.updated_at)
    assert client.get(BASE).json() == first
    with client.app.state.database.session() as session:
        after = session.get(DemoScenarioState, service.SCENARIO_ID)
        assert (after.scenario_version, after.row_revision, after.updated_at) == before_values


def test_complete_flow_versions_order_guard_and_idempotency(client):
    reset(client)
    published = client.post(f"{BASE}/publish-v2").json()
    assert published["scenario_step"] == "V2_AVAILABLE"
    assert published["scenario_version"] == 2
    assert client.post(f"{BASE}/publish-v2").json() == published

    requested = client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST).json()
    assert requested["scenario_step"] == "CANCELLATION_REQUESTED"
    assert requested["scenario_version"] == 3
    assert requested["order_guard"]["pending_cancel_count"] == 4
    assert requested["current_basket"]["submission_stopped"] is True
    assert requested["current_basket"]["submission_stopped"] == requested["order_guard"]["submission_stopped"]
    assert client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST).json() == requested
    conflict = client.post(
        f"{BASE}/stop-and-cancel",
        json={"request_id": "REQ-CANCEL-OTHER", "actor_id": "demo_trader"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "DEMO_REQUEST_ID_CONFLICT"

    partial = client.post(f"{BASE}/advance-cancellation").json()
    assert partial["scenario_step"] == "CANCELLATION_PARTIAL"
    assert partial["scenario_version"] == 4
    assert partial["order_guard"]["pending_cancel_count"] == 2
    completed = client.post(f"{BASE}/advance-cancellation").json()
    assert completed["scenario_step"] == "CANCELLATION_COMPLETED"
    assert completed["scenario_version"] == 5
    assert completed["order_guard"]["canceled_count"] == 4
    assert client.post(f"{BASE}/advance-cancellation").json() == completed

    refreshed = client.post(f"{BASE}/refresh-account").json()
    assert refreshed["scenario_step"] == "ACCOUNT_REFRESHED"
    assert refreshed["scenario_version"] == 6
    assert refreshed["account_snapshot"]["snapshot_id"] == "SNAP-DEMO-101705"
    assert refreshed["rebuild_readiness"] == {"allowed": True, "blocking_reasons": []}
    assert client.post(f"{BASE}/refresh-account").json() == refreshed

    rebuilt = client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST)
    assert rebuilt.status_code == 200
    result = rebuilt.json()
    assert result["scenario_step"] == "REBUILD_SUCCEEDED"
    assert result["scenario_version"] == 7
    assert result["rebuild_readiness"] == {
        "allowed": False,
        "blocking_reasons": [
            {
                "code": "SCENARIO_REBUILD_COMPLETED",
                "message": "本场景已完成重新生成，如需再次演示请先重置场景",
            }
        ],
    }
    assert client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST).json() == result
    conflict = client.post(
        f"{BASE}/rebuild", json={**REBUILD_REQUEST, "request_id": "REQ-REBUILD-OTHER"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "DEMO_REQUEST_ID_CONFLICT"
    assert client.post(f"{BASE}/publish-v2").status_code == 409
    assert len(result["behavior_logs"]) == 9


def test_demo_rebuild_uses_one_request_id_for_http_attempt_and_events(client):
    request_id = "REQ-DEMO-001"
    reset(client)
    run_to_account_refreshed(client)
    response = client.post(
        f"{BASE}/rebuild",
        headers={"X-Request-ID": request_id},
        json={**REBUILD_REQUEST, "request_id": request_id},
    )
    assert response.status_code == 200, response.text
    assert response.headers["X-Request-ID"] == request_id

    with client.app.state.database.session() as session:
        attempt = session.scalar(
            select(BasketGenerationAttempt).where(
                BasketGenerationAttempt.instruction_id == service.REAL_V2_INSTRUCTION_ID
            )
        )
        events = list(
            session.scalars(
                select(InstructionEvent).where(
                    InstructionEvent.instruction_id.in_(
                        [service.REAL_V1_INSTRUCTION_ID, service.REAL_V2_INSTRUCTION_ID]
                    ),
                    InstructionEvent.event_type == "REBUILT",
                )
            )
        )
        assert attempt.request_id == request_id
        assert len(events) == 2
        assert {event.detail["request_id"] for event in events} == {request_id}


def test_rebuild_gate_errors_and_blocking_reason_order(client):
    initial = reset(client)
    response = client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST)
    assert response.status_code == 409
    assert response.json()["code"] == "DEMO_REBUILD_NOT_READY"
    assert [item["code"] for item in response.json()["blocking_reasons"]] == [
        "BASKET_NOT_STOPPED",
        "ACTIVE_REPORTED_ORDERS",
        "ACCOUNT_SNAPSHOT_MISSING",
    ]
    assert initial["rebuild_readiness"]["blocking_reasons"] == response.json()["blocking_reasons"]

    client.post(f"{BASE}/publish-v2")
    stopped = client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST).json()
    assert [item["code"] for item in stopped["rebuild_readiness"]["blocking_reasons"]] == [
        "PENDING_CANCEL_ORDERS",
        "ACCOUNT_SNAPSHOT_MISSING",
    ]
    client.post(f"{BASE}/advance-cancellation")
    completed = client.post(f"{BASE}/advance-cancellation").json()
    assert [item["code"] for item in completed["rebuild_readiness"]["blocking_reasons"]] == [
        "ACCOUNT_SNAPSHOT_MISSING"
    ]


def test_readiness_pure_function_covers_non_api_facts():
    snapshot = {
        "position_updated_at": "2026-07-30T10:17:05+08:00",
        "cash_updated_at": "2026-07-30T10:17:04+08:00",
    }
    readiness = service.calculate_rebuild_readiness(
        scenario_step=DemoScenarioStep.ACCOUNT_REFRESHED,
        scenario_time=datetime(2026, 7, 30, 2, 20, tzinfo=UTC),
        latest_available_signal=None,
        order_guard={
            "submission_stopped": False,
            "reported_count": 1,
            "pending_cancel_count": 1,
        },
        account_snapshot=snapshot,
        config_snapshot={"valid": False},
        generator_available=False,
        generation_in_progress=True,
    )
    assert [item["code"] for item in readiness["blocking_reasons"]] == [
        "NO_AVAILABLE_SIGNAL",
        "BASKET_NOT_STOPPED",
        "ACTIVE_REPORTED_ORDERS",
        "PENDING_CANCEL_ORDERS",
        "ACCOUNT_SNAPSHOT_STALE",
        "CONFIG_INVALID",
        "GENERATOR_UNAVAILABLE",
        "GENERATION_IN_PROGRESS",
    ]


def test_fixed_snapshots_generation_and_decimal_strings(client):
    reset(client)
    refreshed = run_to_account_refreshed(client)
    snapshot = refreshed["account_snapshot"]
    assert snapshot["total_assets"] == "10000000.00"
    assert snapshot["available_cash"] == "4000000.00"
    assert [item["symbol"] for item in snapshot["positions"]] == [
        "SIM001.SZ", "SIM002.SZ", "SIM003.SZ", "SIM004.SZ"
    ]
    assert refreshed["config_snapshot"] == {
        "config_id": "1",
        "account_id": "ACC-DEMO-REAL",
        "strategy_id": "STRAT-DEMO-REAL",
        "version": 1,
        "config_snapshot": {"cash_reserve_ratio": "0.05"},
        "enabled": True,
        "updated_at": "2026-07-30T09:15:00+08:00",
        "valid": True,
    }

    generation = client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST).json()["generation"]
    assert generation["attempt_id"] == "ATT-DEMO-REBUILD-V2"
    assert generation["basket_id"] == "INS-DEMO-REAL-V2"
    assert [item["symbol"] for item in generation["theoretical_adjustments"]] == [
        "SIM001.SZ", "SIM002.SZ", "SIM003.SZ", "SIM004.SZ"
    ]
    assert generation["executable_orders"] == generation["theoretical_adjustments"]
    assert [item["side"] for item in generation["executable_orders"]] == [
        "SELL", "SELL", "SELL", "BUY"
    ]
    sim004 = next(
        item for item in generation["executable_orders"] if item["symbol"] == "SIM004.SZ"
    )
    assert sim004 == {
        "symbol": "SIM004.SZ",
        "side": "BUY",
        "quantity": 103000,
        "price": "50.0000",
        "amount": "5150000.00",
    }
    assert generation["excluded_items"] == []
    assert generation["warnings"] == []
    assert generation["totals"] == {"buy_amount": "5150000.00", "sell_amount": "1650000.00"}
    for item in generation["theoretical_adjustments"] + generation["executable_orders"]:
        assert isinstance(item["price"], str)
        assert isinstance(item["amount"], str)
def test_reset_clears_idempotency_and_allows_fixed_request_ids_again(client):
    initial = reset(client)
    run_to_account_refreshed(client)
    client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST)
    reset_result = reset(client)
    assert reset_result == initial
    assert reset_result["scenario_version"] == 1
    assert reset_result["account_snapshot"] is None
    assert reset_result["generation"] is None
    assert len(reset_result["behavior_logs"]) == 2
    client.post(f"{BASE}/publish-v2")
    assert client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST).status_code == 200
    client.post(f"{BASE}/advance-cancellation")
    client.post(f"{BASE}/advance-cancellation")
    client.post(f"{BASE}/refresh-account")
    assert client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST).status_code == 200


def test_invalid_transitions_unknown_scenario_and_reason(client):
    reset(client)
    assert client.post(f"{BASE}/stop-and-cancel", json=CANCEL_REQUEST).json()["code"] == "INVALID_DEMO_SCENARIO_TRANSITION"
    assert client.post(f"{BASE}/advance-cancellation").json()["code"] == "INVALID_DEMO_SCENARIO_TRANSITION"
    assert client.post(f"{BASE}/refresh-account").json()["code"] == "INVALID_DEMO_SCENARIO_TRANSITION"
    assert client.get("/api/v1/demo/scenarios/UNKNOWN").json()["code"] == "DEMO_SCENARIO_NOT_FOUND"
    response = client.post(f"{BASE}/rebuild", json={**REBUILD_REQUEST, "reason": "OTHER"})
    assert response.status_code == 422
    assert response.json()["code"] == "DEMO_INVALID_REBUILD_REASON"


def test_demo_routes_are_hidden_from_openapi_when_disabled(app_factory):
    disabled = app_factory(demo_mode=False)
    enabled = app_factory(demo_mode=True)
    with TestClient(disabled) as client:
        paths = client.get("/openapi.json").json()["paths"]
        assert not any(path.startswith("/api/v1/demo/scenarios") for path in paths)
        assert client.get(BASE).status_code == 404
        assert client.post(f"{BASE}/reset").status_code == 404
        # 未登录先 401；登录后仍被 DEMO_MODE_DISABLED 拒绝（403）。
        assert client.post("/api/v1/demo/scenarios/fixed").status_code == 401
        authorize(client, disabled, "demo_pm")
        assert client.post("/api/v1/demo/scenarios/fixed").status_code == 403
    with TestClient(enabled) as client:
        paths = client.get("/openapi.json").json()["paths"]
        route = "/api/v1/demo/scenarios/{scenario_id}"
        assert route in paths
        assert f"{route}/rebuild" in paths


def test_scenario_actions_do_not_change_production_instructions_or_signals(fixed_client):
    app = fixed_client.app
    before_instructions = fixed_client.get("/api/v1/instructions", params={"include_history": "true"}).json()
    before_signals = fixed_client.get("/api/v1/signals").json()
    reset(fixed_client)
    run_to_account_refreshed(fixed_client)
    fixed_client.post(f"{BASE}/rebuild", json=REBUILD_REQUEST)
    after_instructions = fixed_client.get("/api/v1/instructions", params={"include_history": "true"}).json()
    after_signals = fixed_client.get("/api/v1/signals").json()

    def is_production(instruction: dict) -> bool:
        return not instruction["instruction_id"].startswith("INS-DEMO-REAL-")

    # 场景操作只能新增 STRAT-DEMO-REAL 家族的真实链路行，不能改动其他生产数据。
    assert [i for i in after_instructions if is_production(i)] == [
        i for i in before_instructions if is_production(i)
    ]
    assert [s for s in after_signals if not s["id"].startswith("SIG-DEMO-REAL-")] == [
        s for s in before_signals if not s["id"].startswith("SIG-DEMO-REAL-")
    ]
    assert {i["instruction_id"] for i in after_instructions if not is_production(i)} == {
        "INS-DEMO-REAL-V1",
        "INS-DEMO-REAL-V2",
    }
    assert {s["id"] for s in after_signals if s["id"].startswith("SIG-DEMO-REAL-")} == {
        "SIG-DEMO-REAL-V1",
        "SIG-DEMO-REAL-V2",
    }
    with app.state.database.session() as session:
        production_count = session.scalar(
            select(func.count())
            .select_from(TradeInstruction)
            .where(TradeInstruction.instruction_id.not_like("INS-DEMO-REAL-%"))
        )
        assert production_count == len([i for i in before_instructions if is_production(i)])
def test_stale_version_is_reread_and_same_request_is_idempotent(app_factory, monkeypatch):
    app = app_factory()
    with app.state.database.session() as session, session.begin():
        state = service.reset_scenario(session, service.SCENARIO_ID)
        state = service.publish_v2(session, service.SCENARIO_ID)
        stale = SimpleNamespace(
            scenario_id=state.scenario_id,
            current_step=state.current_step,
            scenario_version=state.scenario_version,
            row_revision=state.row_revision,
            cancel_request_id=None,
        )
        session.execute(
            update(DemoScenarioState)
            .where(DemoScenarioState.scenario_id == service.SCENARIO_ID)
            .values(
                current_step=DemoScenarioStep.CANCELLATION_REQUESTED,
                scenario_time=service.STEP_TIMES[DemoScenarioStep.CANCELLATION_REQUESTED],
                scenario_version=3,
                row_revision=state.row_revision + 1,
                cancel_request_id=CANCEL_REQUEST["request_id"],
                cancel_actor_id=CANCEL_REQUEST["actor_id"],
            )
        )
        session.expire_all()
        original_get = service._get_state
        calls = 0

        def stale_once(current_session, scenario_id):
            nonlocal calls
            calls += 1
            return stale if calls == 1 else original_get(current_session, scenario_id)

        monkeypatch.setattr(service, "_get_state", stale_once)
        result = service.stop_and_cancel(
            session,
            service.SCENARIO_ID,
            request_id=CANCEL_REQUEST["request_id"],
            actor_id=CANCEL_REQUEST["actor_id"],
        )
        assert result.scenario_version == 3
        assert result.cancel_request_id == CANCEL_REQUEST["request_id"]


def test_stale_advance_version_returns_conflict(app_factory, monkeypatch):
    app = app_factory()
    with app.state.database.session() as session, session.begin():
        service.reset_scenario(session, service.SCENARIO_ID)
        service.publish_v2(session, service.SCENARIO_ID)
        state = service.stop_and_cancel(
            session,
            service.SCENARIO_ID,
            request_id=CANCEL_REQUEST["request_id"],
            actor_id=CANCEL_REQUEST["actor_id"],
        )
        stale = SimpleNamespace(
            scenario_id=state.scenario_id,
            current_step=state.current_step,
            scenario_version=state.scenario_version,
            row_revision=state.row_revision,
        )
        session.execute(
            update(DemoScenarioState)
            .where(DemoScenarioState.scenario_id == service.SCENARIO_ID)
            .values(
                current_step=DemoScenarioStep.CANCELLATION_PARTIAL,
                scenario_time=service.STEP_TIMES[DemoScenarioStep.CANCELLATION_PARTIAL],
                scenario_version=4,
                row_revision=state.row_revision + 1,
            )
        )
        session.expire_all()
        original_get = service._get_state
        calls = 0

        def stale_once(current_session, scenario_id):
            nonlocal calls
            calls += 1
            return stale if calls == 1 else original_get(current_session, scenario_id)

        monkeypatch.setattr(service, "_get_state", stale_once)
        with pytest.raises(BusinessError) as exc_info:
            service.advance_cancellation(session, service.SCENARIO_ID)
        assert exc_info.value.code == "DEMO_SCENARIO_VERSION_CONFLICT"


def test_failed_generation_attempt_never_has_a_basket_id():
    assert service.generation_identity(
        attempt_id="ATTEMPT-FAILED",
        status="FAILED",
        basket_id="MUST-BE-DROPPED",
    ) == {
        "attempt_id": "ATTEMPT-FAILED",
        "basket_id": None,
        "status": "FAILED",
    }
