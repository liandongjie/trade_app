"""PostgreSQL 方言冒烟：CI 设置 POSTGRES_TEST_URL 时执行，本地默认跳过。

覆盖 SQLite 与生产差异最大的三处：JSON/JSONB、Numeric、Enum 与迁移可重复升级。
"""
import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

POSTGRES_URL = os.environ.get("POSTGRES_TEST_URL", "")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL, reason="需要 POSTGRES_TEST_URL 环境变量（CI PostgreSQL job 设置）"
)


def _upgrade_head() -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")


def test_postgres_migrations_upgrade_head():
    _upgrade_head()
    engine = create_engine(POSTGRES_URL)
    tables = set(inspect(engine).get_table_names())
    assert {
        "users",
        "account_strategy_configs",
        "account_strategy_config_events",
        "basket_generation_attempts",
        "demo_scenario_states",
        "trade_instructions",
        "strategy_signals",
    } <= tables
    engine.dispose()


def test_postgres_json_numeric_enum_round_trip():
    _upgrade_head()
    engine = create_engine(POSTGRES_URL)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO strategies (id, name, enabled, created_at) "
                "VALUES (:id, :name, true, now())"
            ),
            {"id": "PG-SMOKE-1", "name": "PG Smoke"},
        )
        connection.execute(
            text(
                "INSERT INTO strategy_signals "
                "(id, strategy_id, signal_time, weights_snapshot, status, available_at, created_at, updated_at) "
                "VALUES (:id, :sid, now(), CAST(:weights AS json), 'AVAILABLE', now(), now(), now())"
            ),
            {"id": "PG-SIG-1", "sid": "PG-SMOKE-1", "weights": '{"symbol": "SIM001.SZ"}'},
        )
        weights = connection.execute(
            text("SELECT weights_snapshot FROM strategy_signals WHERE id = 'PG-SIG-1'")
        ).scalar_one()
        assert weights == {"symbol": "SIM001.SZ"}

        connection.execute(
            text(
                "INSERT INTO trade_accounts "
                "(id, name, product_id, product_name, total_assets, cash_reserve_ratio, "
                "holdings_snapshot, constraints_snapshot, enabled, created_at) "
                "VALUES (:id, :name, :pid, :pname, 10000000.00, 0.05, '[]'::json, '{}'::json, true, now())"
            ),
            {"id": "ACC-PG-SMOKE", "name": "PG 冒烟账户", "pid": "PG-PRODUCT", "pname": "PG 产品"},
        )
        assets = connection.execute(
            text(
                "SELECT total_assets, cash_reserve_ratio FROM trade_accounts "
                "WHERE id = 'ACC-PG-SMOKE'"
            )
        ).one()
        assert float(assets.total_assets) == 10000000.0
        assert float(assets.cash_reserve_ratio) == 0.05

        connection.execute(
            text("DELETE FROM trade_accounts WHERE id = 'ACC-PG-SMOKE'")
        )
        connection.execute(text("DELETE FROM strategy_signals WHERE id = 'PG-SIG-1'"))
        connection.execute(text("DELETE FROM strategies WHERE id = 'PG-SMOKE-1'"))
    engine.dispose()