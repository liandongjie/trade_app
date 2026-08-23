from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.domain.signal_lifecycle import SignalStatus
from app.models import Strategy, StrategySignal, TradeInstruction
from app.services import signal_service
from app.services.errors import BusinessError
from tests.helpers import authorize
from app.services.signal_service import (
    get_latest_available_signal,
    mark_signal_available,
    mark_signal_failed,
    start_signal_update,
)


BASE_TIME = datetime(2026, 7, 30, 1, tzinfo=UTC)
WEIGHTS = [
    {
        "symbol": "600000",
        "symbol_name": "浦发银行",
        "target_weight": "0.1",
        "reference_price": "10",
    }
]


def _add_strategy(app, strategy_id: str = "STRAT-SIGNAL", *, enabled: bool = True) -> None:
    with app.state.database.session() as session, session.begin():
        session.add(
            Strategy(
                id=strategy_id,
                name=f"策略-{strategy_id}",
                enabled=enabled,
                created_at=BASE_TIME,
            )
        )


def _start(
    session,
    signal_id: str,
    *,
    strategy_id: str = "STRAT-SIGNAL",
    signal_time=None,
    now=None,
):
    return start_signal_update(
        session,
        signal_id=signal_id,
        strategy_id=strategy_id,
        signal_time=signal_time or BASE_TIME,
        weights_snapshot=WEIGHTS,
        now=now or BASE_TIME,
    )


def test_available_transition_and_repeat_callback_are_idempotent(app_factory, monkeypatch):
    app = app_factory()
    _add_strategy(app)
    available_time = BASE_TIME + timedelta(minutes=1)

    with app.state.database.session() as session, session.begin():
        signal = _start(session, "SIG-AVAILABLE")
        assert signal.status is SignalStatus.UPDATING
        assert signal.available_at is None

        signal = mark_signal_available(session, signal.id, now=available_time)
        assert signal.status is SignalStatus.AVAILABLE
        assert signal.available_at == signal.updated_at == available_time
        assert signal.error_message is None
        original = (signal.available_at, signal.updated_at, signal.error_message)

        monkeypatch.setattr(
            signal_service,
            "utc_now",
            lambda: (_ for _ in ()).throw(AssertionError("幂等回调不应获取新时间")),
        )
        repeated = mark_signal_available(session, signal.id)
        assert (repeated.available_at, repeated.updated_at, repeated.error_message) == original

        with pytest.raises(BusinessError) as exc_info:
            mark_signal_failed(session, signal.id, error_message="不能覆盖成功终态")
        assert exc_info.value.code == "INVALID_SIGNAL_STATE_TRANSITION"
        assert (signal.available_at, signal.updated_at, signal.error_message) == original


def test_failed_transition_repeat_and_conflicting_callback(app_factory, monkeypatch):
    app = app_factory()
    _add_strategy(app)
    failed_time = BASE_TIME + timedelta(minutes=2)

    with app.state.database.session() as session, session.begin():
        signal = _start(session, "SIG-FAILED")
        signal = mark_signal_failed(
            session,
            signal.id,
            error_message="  上游校验失败  ",
            now=failed_time,
        )
        assert signal.status is SignalStatus.FAILED
        assert signal.error_message == "上游校验失败"
        assert signal.available_at is None
        assert signal.updated_at == failed_time
        original = (signal.available_at, signal.updated_at, signal.error_message)

        monkeypatch.setattr(
            signal_service,
            "utc_now",
            lambda: (_ for _ in ()).throw(AssertionError("幂等回调不应获取新时间")),
        )
        repeated = mark_signal_failed(session, signal.id, error_message=" 上游校验失败 ")
        assert (repeated.available_at, repeated.updated_at, repeated.error_message) == original

        with pytest.raises(BusinessError) as exc_info:
            mark_signal_failed(session, signal.id, error_message="不同错误")
        assert exc_info.value.code == "INVALID_SIGNAL_STATE_TRANSITION"
        with pytest.raises(BusinessError) as exc_info:
            mark_signal_available(session, signal.id)
        assert exc_info.value.code == "INVALID_SIGNAL_STATE_TRANSITION"
        assert (signal.available_at, signal.updated_at, signal.error_message) == original


def test_start_rejects_duplicate_id_and_failed_reason_is_required(app_factory):
    app = app_factory()
    _add_strategy(app)

    with app.state.database.session() as session, session.begin():
        signal = _start(session, "SIG-DUPLICATE")
        with pytest.raises(BusinessError) as exc_info:
            _start(session, signal.id, now=BASE_TIME + timedelta(minutes=1))
        assert exc_info.value.code == "SIGNAL_ID_ALREADY_EXISTS"
        assert exc_info.value.http_status == 409

        with pytest.raises(BusinessError) as exc_info:
            mark_signal_failed(session, signal.id, error_message="   ")
        assert exc_info.value.code == "SIGNAL_FAILURE_REASON_REQUIRED"
        assert exc_info.value.http_status == 422
        assert signal.status is SignalStatus.UPDATING


def test_latest_available_ignores_newer_updating_and_failed_then_advances(app_factory):
    app = app_factory()
    _add_strategy(app)

    with app.state.database.session() as session, session.begin():
        old = _start(session, "SIG-OLD", signal_time=BASE_TIME)
        mark_signal_available(session, old.id, now=BASE_TIME + timedelta(minutes=1))

        updating = _start(
            session,
            "SIG-UPDATING",
            signal_time=BASE_TIME + timedelta(hours=1),
            now=BASE_TIME + timedelta(hours=1),
        )
        failed = _start(
            session,
            "SIG-NEWER-FAILED",
            signal_time=BASE_TIME + timedelta(hours=2),
            now=BASE_TIME + timedelta(hours=2),
        )
        mark_signal_failed(session, failed.id, error_message="解析失败", now=BASE_TIME + timedelta(hours=2, minutes=1))

        assert get_latest_available_signal(session, "STRAT-SIGNAL").id == old.id
        mark_signal_available(session, updating.id, now=BASE_TIME + timedelta(hours=1, minutes=1))
        assert get_latest_available_signal(session, "STRAT-SIGNAL").id == updating.id


def test_latest_available_is_strategy_scoped_and_allows_disabled_strategy(app_factory):
    app = app_factory()
    _add_strategy(app, "STRAT-ONE")
    _add_strategy(app, "STRAT-DISABLED", enabled=False)

    with app.state.database.session() as session, session.begin():
        first = _start(session, "SIG-ONE", strategy_id="STRAT-ONE")
        mark_signal_available(session, first.id, now=BASE_TIME + timedelta(minutes=1))
        disabled = _start(session, "SIG-DISABLED", strategy_id="STRAT-DISABLED")
        mark_signal_available(session, disabled.id, now=BASE_TIME + timedelta(minutes=2))

        assert get_latest_available_signal(session, "STRAT-ONE").id == first.id
        assert get_latest_available_signal(session, "STRAT-DISABLED").id == disabled.id


def test_latest_available_has_stable_tie_breakers(app_factory):
    app = app_factory()
    _add_strategy(app)

    with app.state.database.session() as session, session.begin():
        first = _start(session, "SIG-A", now=BASE_TIME)
        mark_signal_available(session, first.id, now=BASE_TIME + timedelta(minutes=1))
        second = _start(session, "SIG-B", now=BASE_TIME + timedelta(seconds=1))
        mark_signal_available(session, second.id, now=BASE_TIME + timedelta(minutes=2))
        assert get_latest_available_signal(session, "STRAT-SIGNAL").id == second.id

        third = _start(session, "SIG-C", now=BASE_TIME + timedelta(seconds=2))
        mark_signal_available(session, third.id, now=BASE_TIME + timedelta(minutes=2))
        assert get_latest_available_signal(session, "STRAT-SIGNAL").id == third.id

        fourth = _start(session, "SIG-D", now=BASE_TIME + timedelta(seconds=2))
        mark_signal_available(session, fourth.id, now=BASE_TIME + timedelta(minutes=2))
        assert get_latest_available_signal(session, "STRAT-SIGNAL").id == fourth.id


def test_latest_available_errors_are_explicit(app_factory):
    app = app_factory()
    _add_strategy(app)

    with app.state.database.session() as session, session.begin():
        _start(session, "SIG-ONLY-UPDATING")
        with pytest.raises(BusinessError) as exc_info:
            get_latest_available_signal(session, "STRAT-SIGNAL")
        assert exc_info.value.code == "LATEST_AVAILABLE_SIGNAL_NOT_FOUND"
        assert exc_info.value.http_status == 404

        with pytest.raises(BusinessError) as exc_info:
            get_latest_available_signal(session, "STRAT-MISSING")
        assert exc_info.value.code == "STRATEGY_NOT_FOUND"
        assert exc_info.value.http_status == 404


def test_signal_list_has_stable_business_time_order(app_factory):
    app = app_factory()
    _add_strategy(app, "STRAT-ONE")
    _add_strategy(app, "STRAT-TWO")

    with app.state.database.session() as session, session.begin():
        _start(
            session,
            "SIG-NEWEST",
            strategy_id="STRAT-TWO",
            signal_time=BASE_TIME + timedelta(hours=2),
        )
        _start(
            session,
            "SIG-A-CREATED-LATER",
            strategy_id="STRAT-ONE",
            signal_time=BASE_TIME + timedelta(hours=1),
            now=BASE_TIME + timedelta(minutes=2),
        )
        _start(
            session,
            "SIG-Z-CREATED-EARLIER",
            strategy_id="STRAT-ONE",
            signal_time=BASE_TIME + timedelta(hours=1),
            now=BASE_TIME + timedelta(minutes=1),
        )
        _start(session, "SIG-TIE-Z", strategy_id="STRAT-TWO")
        _start(session, "SIG-TIE-A", strategy_id="STRAT-ONE")

    with TestClient(app) as client:
        authorize(client, app, "demo_trader")
        response = client.get("/api/v1/signals")

    assert response.status_code == 200
    assert [signal["id"] for signal in response.json()] == [
        "SIG-NEWEST",
        "SIG-A-CREATED-LATER",
        "SIG-Z-CREATED-EARLIER",
        "SIG-TIE-Z",
        "SIG-TIE-A",
    ]


def test_signal_read_apis_are_compatible_and_do_not_generate_instructions(fixed_client):
    app = fixed_client.app
    with app.state.database.session() as session:
        before_count = session.scalar(select(func.count()).select_from(TradeInstruction))

    signals = fixed_client.get("/api/v1/signals")
    assert signals.status_code == 200
    assert len(signals.json()) == 3
    expected_fields = {
        "id",
        "strategy_id",
        "strategy_name",
        "signal_time",
        "weights",
        "created_at",
        "status",
        "error_message",
        "available_at",
        "updated_at",
    }
    assert expected_fields <= set(signals.json()[0])

    latest = fixed_client.get(
        "/api/v1/signals/latest-available", params={"strategy_id": "STRAT-ALPHA"}
    )
    assert latest.status_code == 200
    assert latest.json()["id"] == "SIG-ALPHA-2"
    assert latest.json()["status"] == "AVAILABLE"

    with app.state.database.session() as session:
        assert session.scalar(select(func.count()).select_from(TradeInstruction)) == before_count


def test_latest_available_api_validates_strategy(app_factory):
    app = app_factory()
    _add_strategy(app)
    with TestClient(app) as client:
        authorize(client, app, "demo_trader")
        assert client.get("/api/v1/signals/latest-available").status_code == 422
        assert client.get(
            "/api/v1/signals/latest-available", params={"strategy_id": ""}
        ).status_code == 422

        missing_signal = client.get(
            "/api/v1/signals/latest-available", params={"strategy_id": "STRAT-SIGNAL"}
        )
        assert missing_signal.status_code == 404
        assert missing_signal.json()["code"] == "LATEST_AVAILABLE_SIGNAL_NOT_FOUND"

        missing_strategy = client.get(
            "/api/v1/signals/latest-available", params={"strategy_id": "STRAT-MISSING"}
        )
        assert missing_strategy.status_code == 404
        assert missing_strategy.json()["code"] == "STRATEGY_NOT_FOUND"
