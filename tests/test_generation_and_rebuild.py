from sqlalchemy import func, select

from app.domain.state_machine import InstructionStatus
from app.models import (
    InstructionEvent,
    StrategyAccountBinding,
    TradeAccount,
    TradeInstruction,
)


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
