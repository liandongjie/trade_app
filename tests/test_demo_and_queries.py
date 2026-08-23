from datetime import timedelta

from fastapi.testclient import TestClient

from app.domain.signal_lifecycle import SignalStatus
from app.models import Strategy, StrategySignal
from app.services.demo_service import load_fixed_scenario
from tests.helpers import authorize
from app.utils.time import business_day_utc_range


def test_fixed_scenario_is_repeatable_and_reset_can_reload(pm_client):
    first = pm_client.post("/api/v1/demo/scenarios/fixed")
    second = pm_client.post("/api/v1/demo/scenarios/fixed")
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert second.json()["strategies"] == 2
    assert second.json()["accounts"] == 3
    assert second.json()["signals"] == 3
    assert second.json()["instructions"] == 8

    assert pm_client.post("/api/v1/demo/reset").status_code == 200
    assert pm_client.get("/api/v1/instructions").json() == []
    assert pm_client.post("/api/v1/demo/scenarios/fixed").json() == first.json()


def test_demo_endpoints_are_forbidden_and_actions_adjusted(app_factory):
    app = app_factory(demo_mode=False)
    with app.state.database.session() as session, session.begin():
        load_fixed_scenario(session, "Asia/Shanghai")
    with TestClient(app) as client:
        authorize(client, app, "demo_pm")
        assert client.post("/api/v1/demo/reset").status_code == 403
        assert client.post("/api/v1/demo/scenarios/fixed").status_code == 403
        assert client.post(
            "/api/v1/demo/signals",
            json={
                "strategy_id": "missing",
                "weights": [
                    {
                        "symbol": "600000",
                        "symbol_name": "浦发银行",
                        "target_weight": "0.1",
                        "reference_price": "10",
                    }
                ],
            },
        ).status_code == 403
        assert client.post(
            "/api/v1/instructions/missing/advance-execution",
            json={"target_progress": "10"},
        ).status_code == 403
        instructions = client.get("/api/v1/instructions").json()
        assert all("advance_execution" not in row["allowed_actions"] for row in instructions)


def test_dashboard_today_uses_asia_shanghai_boundary(app_factory):
    app = app_factory()
    start, end = business_day_utc_range("Asia/Shanghai")
    with app.state.database.session() as session, session.begin():
        strategy = Strategy(id="S-TIME", name="时区测试", enabled=True, created_at=start)
        session.add(strategy)
        session.flush()
        session.add_all(
            [
                StrategySignal(
                    id="SIG-TODAY",
                    strategy_id=strategy.id,
                    signal_time=start + timedelta(minutes=30),
                    weights_snapshot=[],
                    status=SignalStatus.AVAILABLE,
                    error_message=None,
                    available_at=start + timedelta(minutes=30),
                    created_at=start,
                    updated_at=start + timedelta(minutes=30),
                ),
                StrategySignal(
                    id="SIG-YESTERDAY",
                    strategy_id=strategy.id,
                    signal_time=start - timedelta(minutes=1),
                    weights_snapshot=[],
                    status=SignalStatus.AVAILABLE,
                    error_message=None,
                    available_at=start - timedelta(minutes=1),
                    created_at=start - timedelta(minutes=1),
                    updated_at=start - timedelta(minutes=1),
                ),
                StrategySignal(
                    id="SIG-TOMORROW",
                    strategy_id=strategy.id,
                    signal_time=end,
                    weights_snapshot=[],
                    status=SignalStatus.AVAILABLE,
                    error_message=None,
                    available_at=end,
                    created_at=end,
                    updated_at=end,
                ),
            ]
        )
    with TestClient(app) as client:
        authorize(client, app, "demo_trader")
        response = client.get("/api/v1/dashboard/summary")
        assert response.status_code == 200
        assert response.json()["today_signal_count"] == 1


def test_health_filters_history_and_business_time_output(fixed_client):
    health = fixed_client.get("/api/v1/health")
    assert health.json() == {"status": "ok", "app_env": "test", "demo_mode": True}

    current = fixed_client.get(
        "/api/v1/instructions", params={"strategy_id": "STRAT-ALPHA"}
    ).json()
    history = fixed_client.get(
        "/api/v1/instructions",
        params={"strategy_id": "STRAT-ALPHA", "include_history": "true"},
    ).json()
    assert len(history) == len(current) + 1
    assert all(row["status"] != "REPLACED" for row in current)
    assert any(row["status"] == "REPLACED" for row in history)
    assert all(row["generated_at"].endswith("+08:00") for row in history)
