from copy import deepcopy

from sqlalchemy import func, select

from app.domain.state_machine import InstructionStatus
from app.models import (
    BasketGenerationAttempt,
    InstructionEvent,
    StrategySignal,
    StrategyAccountBinding,
    TradeAccount,
    TradeInstruction,
)
from app.services.config_service import upsert_config
from app.services.instruction_service import (
    generate_instructions_for_signal,
    rebuild_instruction,
)
from app.utils.time import utc_now


def test_signal_generation_respects_enabled_bindings_and_accounts_differ(fixed_client):
    response = fixed_client.get(
        "/api/v1/instructions",
        params={"strategy_id": "STRAT-ALPHA", "include_history": "true"},
    )
    assert response.status_code == 200
    rows = response.json()
    assert {row["account_id"] for row in rows} == {"ACC-A", "ACC-B"}

    signal_rows = [row for row in rows if row["signal_id"] == "SIG-ALPHA-1" and row["version"] == 1]
    assert len(signal_rows) == 2
    assert signal_rows[0]["target_market_value"] != signal_rows[1]["target_market_value"]
    details = [fixed_client.get(f"/api/v1/instructions/{row['instruction_id']}").json() for row in signal_rows]
    assert details[0]["items"] != details[1]["items"]


def test_same_account_runs_two_strategies_without_instruction_merging(fixed_client):
    app = fixed_client.app
    with app.state.database.session() as session:
        strategy_ids = set(
            session.scalars(
                select(StrategyAccountBinding.strategy_id).where(
                    StrategyAccountBinding.account_id == "ACC-A",
                    StrategyAccountBinding.enabled.is_(True),
                )
            )
        )
        instructions = list(
            session.scalars(
                select(TradeInstruction).where(
                    TradeInstruction.account_id == "ACC-A",
                    TradeInstruction.rebuild_from_id.is_(None),
                )
            )
        )

    assert strategy_ids == {"STRAT-ALPHA", "STRAT-DEF"}
    by_strategy = {instruction.strategy_id: instruction for instruction in instructions}
    assert {"STRAT-ALPHA", "STRAT-DEF"} <= set(by_strategy)
    assert by_strategy["STRAT-ALPHA"].signal_id != by_strategy["STRAT-DEF"].signal_id
    assert (
        by_strategy["STRAT-ALPHA"].instruction_id
        != by_strategy["STRAT-DEF"].instruction_id
    )


def test_rebuild_keeps_old_snapshot_and_links_both_versions(fixed_client):
    old_id = "INS-DEMO-ALPHA-1-A-V1"
    new_id = "INS-DEMO-ALPHA-1-A-V2"
    old = fixed_client.get(f"/api/v1/instructions/{old_id}").json()
    new = fixed_client.get(f"/api/v1/instructions/{new_id}").json()

    assert old["status"] == InstructionStatus.REPLACED
    assert old["replaced_by_id"] == new_id
    assert new["rebuild_from_id"] == old_id
    assert new["version"] == 2
    assert old["generation_context"] != new["generation_context"]
    assert old["planned_buy_amount"] != new["planned_buy_amount"] or old["items"] != new["items"]
    assert [entry["version"] for entry in new["version_chain"]] == [1, 2]


def test_same_old_instruction_cannot_be_rebuilt_twice_without_side_effect(fixed_client):
    app = fixed_client.app
    old_id = "INS-DEMO-ALPHA-1-A-V1"
    with app.state.database.session() as session:
        before_events = session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == old_id)
        )
        before_instructions = session.scalar(select(func.count()).select_from(TradeInstruction))

    response = fixed_client.post(
        f"/api/v1/instructions/{old_id}/rebuild", json={"reason": "重复重建"}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE_TRANSITION"
    with app.state.database.session() as session:
        assert session.scalar(select(func.count()).select_from(TradeInstruction)) == before_instructions
        assert session.scalar(
            select(func.count()).select_from(InstructionEvent).where(InstructionEvent.instruction_id == old_id)
        ) == before_events


def test_rebuild_reads_current_account_and_increments_version(fixed_client):
    app = fixed_client.app
    instruction_id = "INS-DEMO-ALPHA-1-B-V1"
    fixed_client.post(f"/api/v1/instructions/{instruction_id}/rebuild", json={"reason": "刷新账户"})
    # 已确认状态允许重建；新版本 ID 由服务生成 UUID，版本关系通过详情核对。
    old = fixed_client.get(f"/api/v1/instructions/{instruction_id}").json()
    assert old["status"] == "REPLACED"
    new = fixed_client.get(f"/api/v1/instructions/{old['replaced_by_id']}").json()
    assert new["version"] == 2
    assert new["instruction_id"] != old["instruction_id"]
    assert new["rebuild_from_id"] == old["instruction_id"]
    with app.state.database.session() as session:
        assert session.get(TradeAccount, "ACC-B") is not None


def test_rebuild_uses_latest_strategy_config_and_preserves_v1_snapshot(fixed_client):
    app = fixed_client.app
    signal_id = "SIG-CONFIG-REGRESSION"
    with app.state.database.session() as session, session.begin():
        source = session.get(StrategySignal, "SIG-ALPHA-1")
        signal = StrategySignal(
            id=signal_id,
            strategy_id=source.strategy_id,
            signal_time=utc_now(),
            weights_snapshot=deepcopy(source.weights_snapshot),
        )
        session.add(signal)
        upsert_config(
            session,
            account_id="ACC-B",
            strategy_id=signal.strategy_id,
            config_snapshot={"cash_reserve_ratio": "0.10"},
            actor="demo_pm",
        )
        old = next(
            item
            for item in generate_instructions_for_signal(session, signal)
            if item.account_id == "ACC-B"
        )
        old_id = old.instruction_id
        old_target = old.target_market_value
        old_context = deepcopy(old.generation_context)
        config = upsert_config(
            session,
            account_id="ACC-B",
            strategy_id=signal.strategy_id,
            config_snapshot={"cash_reserve_ratio": "0.50"},
            actor="demo_pm",
        )
        rebuilt = rebuild_instruction(session, old_id)
        new_target = rebuilt.target_market_value
        new_context = deepcopy(rebuilt.generation_context)

    assert old_context["account_strategy_config"]["config_version"] == 1
    assert new_context["account_strategy_config"]["config_version"] == config.version == 2
    assert new_target < old_target
    with app.state.database.session() as session:
        persisted_old = session.get(TradeInstruction, old_id)
        assert persisted_old.generation_context == old_context
        assert persisted_old.target_market_value == old_target


def test_rebuild_with_new_signal_records_actual_instruction_and_attempt_inputs(fixed_client):
    app = fixed_client.app
    old_id = "INS-DEMO-ALPHA-1-B-V1"
    request_id = "REQ-NEW-SIGNAL-001"
    with app.state.database.session() as session, session.begin():
        signal = session.get(StrategySignal, "SIG-ALPHA-2")
        rebuilt = rebuild_instruction(
            session,
            old_id,
            signal=signal,
            request_id=request_id,
            id_factory=lambda signal_id, account_id, version: (
                f"INS-{signal_id}-{account_id}-REGRESSION-V{version}"
            ),
        )
        rebuilt_id = rebuilt.instruction_id

    with app.state.database.session() as session:
        persisted = session.get(TradeInstruction, rebuilt_id)
        attempt = session.scalar(
            select(BasketGenerationAttempt).where(
                BasketGenerationAttempt.instruction_id == rebuilt_id
            )
        )
        assert persisted.signal_id == "SIG-ALPHA-2"
        assert persisted.strategy_id == "STRAT-ALPHA"
        assert attempt.signal_id == "SIG-ALPHA-2"
        assert attempt.strategy_id == "STRAT-ALPHA"
        assert attempt.request_id == request_id


def test_version_chain_follows_lineage_across_different_signals(fixed_client):
    app = fixed_client.app
    old_id = "INS-DEMO-ALPHA-1-B-V1"
    with app.state.database.session() as session, session.begin():
        rebuilt = rebuild_instruction(
            session,
            old_id,
            signal=session.get(StrategySignal, "SIG-ALPHA-2"),
        )
        rebuilt_id = rebuilt.instruction_id

    detail = fixed_client.get(f"/api/v1/instructions/{rebuilt_id}")
    assert detail.status_code == 200
    assert [row["instruction_id"] for row in detail.json()["version_chain"]] == [
        old_id,
        rebuilt_id,
    ]
    with app.state.database.session() as session:
        assert session.get(TradeInstruction, old_id).signal_id == "SIG-ALPHA-1"
        assert session.get(TradeInstruction, rebuilt_id).signal_id == "SIG-ALPHA-2"

def test_rebuild_request_id_is_scoped_to_the_same_instruction(fixed_client):
    """同一 request_id 重放只允许命中同一指令；换指令必须换 request_id。"""
    first_id = "INS-DEMO-DEF-1-A-V1"
    first = fixed_client.post(
        f"/api/v1/instructions/{first_id}/rebuild",
        headers={"X-Request-ID": "REQ-SCOPED-001"},
        json={"reason": "第一次重建"},
    )
    assert first.status_code == 200, first.text
    first_new_id = first.json()["instruction_id"]

    app = fixed_client.app
    with app.state.database.session() as session:
        before_attempts = session.scalar(
            select(func.count()).select_from(BasketGenerationAttempt).where(
                BasketGenerationAttempt.request_id == "REQ-SCOPED-001"
            )
        )

    replay = fixed_client.post(
        f"/api/v1/instructions/{first_id}/rebuild",
        headers={"X-Request-ID": "REQ-SCOPED-001"},
        json={"reason": "重放"},
    )
    assert replay.status_code == 200
    assert replay.json()["instruction_id"] == first_new_id
    with app.state.database.session() as session:
        assert session.scalar(
            select(func.count()).select_from(BasketGenerationAttempt).where(
                BasketGenerationAttempt.request_id == "REQ-SCOPED-001"
            )
        ) == before_attempts == 1
        assert session.scalar(
            select(func.count()).select_from(TradeInstruction).where(
                TradeInstruction.rebuild_from_id == first_id
            )
        ) == 1

    other_id = "INS-DEMO-ALPHA-1-B-V1"
    reused = fixed_client.post(
        f"/api/v1/instructions/{other_id}/rebuild",
        headers={"X-Request-ID": "REQ-SCOPED-001"},
        json={"reason": "复用 request_id"},
    )
    assert reused.status_code == 409
    assert reused.json()["code"] == "REQUEST_ID_REUSED"
    # 被复用的 request_id 不得污染第二次指令：它仍可被自己的 request_id 重建。
    fresh = fixed_client.post(
        f"/api/v1/instructions/{other_id}/rebuild",
        headers={"X-Request-ID": "REQ-SCOPED-002"},
        json={"reason": "新 request_id"},
    )
    assert fresh.status_code == 200, fresh.text


def test_failed_rebuild_request_id_cannot_be_reused_after_state_recovers(fixed_client):
    app = fixed_client.app
    instruction_id = "INS-DEMO-DEF-1-C-V1"
    request_id = "REQ-FAILED-REUSE-001"
    first = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/rebuild",
        headers={"X-Request-ID": request_id},
        json={},
    )
    assert first.status_code == 409
    assert first.json()["code"] == "INVALID_STATE_TRANSITION"

    with app.state.database.session() as session, session.begin():
        instruction = session.get(TradeInstruction, instruction_id)
        instruction.status = InstructionStatus.PENDING_CONFIRM
    with app.state.database.session() as session:
        before_attempts = session.scalar(
            select(func.count()).select_from(BasketGenerationAttempt).where(
                BasketGenerationAttempt.request_id == request_id
            )
        )
        before_successors = session.scalar(
            select(func.count()).select_from(TradeInstruction).where(
                TradeInstruction.rebuild_from_id == instruction_id
            )
        )

    replay = fixed_client.post(
        f"/api/v1/instructions/{instruction_id}/rebuild",
        headers={"X-Request-ID": request_id},
        json={},
    )
    assert replay.status_code == 409
    assert replay.json()["code"] == "REQUEST_ID_PREVIOUSLY_FAILED"
    assert replay.json()["code"] != "DATABASE_CONFLICT"
    with app.state.database.session() as session:
        assert session.scalar(
            select(func.count()).select_from(BasketGenerationAttempt).where(
                BasketGenerationAttempt.request_id == request_id
            )
        ) == before_attempts == 1
        assert session.scalar(
            select(func.count()).select_from(TradeInstruction).where(
                TradeInstruction.rebuild_from_id == instruction_id
            )
        ) == before_successors == 0


def test_http_request_id_reaches_attempt_and_rebuild_events(fixed_client):
    app = fixed_client.app
    old_id = "INS-DEMO-ALPHA-1-B-V1"
    request_id = "REQ-HTTP-AUDIT-001"
    response = fixed_client.post(
        f"/api/v1/instructions/{old_id}/rebuild",
        headers={"X-Request-ID": request_id},
        json={"reason": "审计链路回归"},
    )
    assert response.status_code == 200, response.text
    rebuilt_id = response.json()["instruction_id"]

    with app.state.database.session() as session:
        attempt = session.scalar(
            select(BasketGenerationAttempt).where(
                BasketGenerationAttempt.instruction_id == rebuilt_id
            )
        )
        events = list(
            session.scalars(
                select(InstructionEvent).where(
                    InstructionEvent.instruction_id.in_([old_id, rebuilt_id]),
                    InstructionEvent.event_type == "REBUILT",
                )
            )
        )
        assert attempt.request_id == request_id
        assert len(events) == 2
        assert {event.detail["request_id"] for event in events} == {request_id}


def test_request_id_context_is_reset_between_independent_http_requests(fixed_client):
    app = fixed_client.app
    first_id = "INS-DEMO-DEF-1-A-V1"
    second_id = "INS-DEMO-ALPHA-1-B-V1"
    first_request_id = "REQ-CONTEXT-FIRST"
    first = fixed_client.post(
        f"/api/v1/instructions/{first_id}/retry",
        headers={"X-Request-ID": first_request_id},
        json={},
    )
    second = fixed_client.post(f"/api/v1/instructions/{second_id}/rebuild", json={})
    assert first.status_code == 200
    assert second.status_code == 200
    second_request_id = second.headers["X-Request-ID"]
    assert second_request_id != first_request_id

    with app.state.database.session() as session:
        second_event = session.scalar(
            select(InstructionEvent).where(
                InstructionEvent.instruction_id == second_id,
                InstructionEvent.event_type == "REBUILT",
            )
        )
        assert second_event.detail["request_id"] == second_request_id
