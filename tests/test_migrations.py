from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.config import get_settings


ROOT = Path(__file__).resolve().parents[1]
INITIAL_REVISION = "241d0e5dd115"
SIGNAL_PREVIOUS_REVISION = "8a6c2f1d9b4e"
DEMO_PREVIOUS_HEAD_REVISION = "a4b5c6d7e8f9"
HEAD_REVISION = "b6c7d8e9f0a1"


def _upgrade(monkeypatch, database_path: Path, revision: str) -> str:
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), revision)
    finally:
        get_settings.cache_clear()
    return database_url


def _downgrade(monkeypatch, database_path: Path, revision: str) -> str:
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    try:
        command.downgrade(Config(str(ROOT / "alembic.ini")), revision)
    finally:
        get_settings.cache_clear()
    return database_url


def test_existing_initial_database_backfills_product_and_updated_at(monkeypatch, tmp_path):
    database_path = tmp_path / "legacy.db"
    database_url = _upgrade(monkeypatch, database_path, INITIAL_REVISION)
    engine = create_engine(database_url)
    generated_at = "2026-07-21 01:31:00.000000"
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO strategies (id, name, enabled, created_at) "
                "VALUES ('S-LEGACY', '旧策略', 1, :created_at)"
            ),
            {"created_at": generated_at},
        )
        connection.execute(
            text(
                "INSERT INTO trade_accounts "
                "(id, name, total_assets, cash_reserve_ratio, holdings_snapshot, "
                "constraints_snapshot, enabled, created_at) VALUES "
                "('A-LEGACY', '旧产品名称', 1000000, 0.05, '[]', '{}', 1, :created_at)"
            ),
            {"created_at": generated_at},
        )
        connection.execute(
            text(
                "INSERT INTO strategy_signals "
                "(id, strategy_id, signal_time, weights_snapshot, created_at) VALUES "
                "('SIG-LEGACY', 'S-LEGACY', :created_at, '[]', :created_at)"
            ),
            {"created_at": generated_at},
        )
        connection.execute(
            text(
                "INSERT INTO trade_instructions "
                "(instruction_id, strategy_id, signal_id, account_id, version, "
                "rebuild_from_id, replaced_by_id, generation_context, target_market_value, "
                "planned_buy_amount, planned_sell_amount, amount_diff, status, generated_at, "
                "confirmed_at, completed_at, cancel_reason, error_message) VALUES "
                "('I-LEGACY', 'S-LEGACY', 'SIG-LEGACY', 'A-LEGACY', 1, NULL, NULL, '{}', "
                "100000, 0, 0, 0, 'PENDING_CONFIRM', :generated_at, NULL, NULL, NULL, NULL)"
            ),
            {"generated_at": generated_at},
        )
    engine.dispose()

    _upgrade(monkeypatch, database_path, "head")
    engine = create_engine(database_url)
    account_columns = {column["name"]: column for column in inspect(engine).get_columns("trade_accounts")}
    instruction_columns = {
        column["name"]: column for column in inspect(engine).get_columns("trade_instructions")
    }
    signal_columns = {
        column["name"]: column for column in inspect(engine).get_columns("strategy_signals")
    }
    with engine.connect() as connection:
        account = connection.execute(
            text(
                "SELECT product_id, product_name FROM trade_accounts WHERE id = 'A-LEGACY'"
            )
        ).one()
        instruction = connection.execute(
            text(
                "SELECT generated_at, updated_at FROM trade_instructions "
                "WHERE instruction_id = 'I-LEGACY'"
            )
        ).one()
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        signal = connection.execute(
            text(
                "SELECT status, error_message, available_at, created_at, updated_at "
                "FROM strategy_signals WHERE id = 'SIG-LEGACY'"
            )
        ).one()
    engine.dispose()

    assert account == ("A-LEGACY", "旧产品名称")
    assert instruction.updated_at == instruction.generated_at
    assert account_columns["product_id"]["nullable"] is False
    assert account_columns["product_name"]["nullable"] is False
    assert instruction_columns["updated_at"]["nullable"] is False
    assert signal.status == "AVAILABLE"
    assert signal.error_message is None
    assert signal.available_at == signal.created_at == signal.updated_at
    assert signal_columns["status"]["nullable"] is False
    assert signal_columns["updated_at"]["nullable"] is False
    assert revision == HEAD_REVISION


def test_alembic_creates_missing_relative_sqlite_parent(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    database_path = Path("nested") / "trade.db"
    database_url = f"sqlite:///./{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    alembic_config = Config(str(ROOT / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(ROOT / "migrations"))
    try:
        command.upgrade(alembic_config, "head")
    finally:
        get_settings.cache_clear()

    assert database_path.parent.is_dir()
    assert database_path.is_file()


def test_fresh_database_upgrades_directly_to_head(monkeypatch, tmp_path):
    database_path = tmp_path / "fresh.db"
    database_url = _upgrade(monkeypatch, database_path, "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    with engine.connect() as connection:
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
    assert revision == HEAD_REVISION
    assert {"product_id", "product_name"} <= {
        column["name"] for column in inspector.get_columns("trade_accounts")
    }
    assert "updated_at" in {
        column["name"] for column in inspector.get_columns("trade_instructions")
    }
    assert {"status", "error_message", "available_at", "updated_at"} <= {
        column["name"] for column in inspector.get_columns("strategy_signals")
    }
    assert "demo_scenario_states" in inspector.get_table_names()
    engine.dispose()


def test_signal_lifecycle_migration_can_downgrade_and_upgrade(monkeypatch, tmp_path):
    database_path = tmp_path / "signal-lifecycle.db"
    database_url = _upgrade(monkeypatch, database_path, "head")

    _downgrade(monkeypatch, database_path, SIGNAL_PREVIOUS_REVISION)
    engine = create_engine(database_url)
    downgraded_columns = {
        column["name"] for column in inspect(engine).get_columns("strategy_signals")
    }
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == SIGNAL_PREVIOUS_REVISION
    engine.dispose()
    assert not {"status", "error_message", "available_at", "updated_at"} & downgraded_columns

    _upgrade(monkeypatch, database_path, "head")
    engine = create_engine(database_url)
    upgraded_columns = {
        column["name"] for column in inspect(engine).get_columns("strategy_signals")
    }
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == HEAD_REVISION
    engine.dispose()
    assert {"status", "error_message", "available_at", "updated_at"} <= upgraded_columns


def test_latest_migrations_add_new_tables_and_round_trip(monkeypatch, tmp_path):
    database_path = tmp_path / "demo-scenario.db"
    database_url = _upgrade(monkeypatch, database_path, DEMO_PREVIOUS_HEAD_REVISION)
    engine = create_engine(database_url)
    before_tables = set(inspect(engine).get_table_names())
    before_columns = {
        table: [column["name"] for column in inspect(engine).get_columns(table)]
        for table in before_tables
        if table != "alembic_version"
    }
    engine.dispose()

    _upgrade(monkeypatch, database_path, "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == before_tables | {
        "users",
        "account_strategy_configs",
        "account_strategy_config_events",
        "basket_generation_attempts",
    }
    assert {
        "scenario_id",
        "current_step",
        "scenario_time",
        "scenario_version",
        "row_revision",
        "cancel_request_id",
        "cancel_actor_id",
        "rebuild_request_id",
        "rebuild_actor_id",
        "rebuild_reason",
        "real_v1_instruction_id",
        "real_v2_instruction_id",
        "real_attempt_id",
        "created_at",
        "updated_at",
    } == {column["name"] for column in inspector.get_columns("demo_scenario_states")}
    after_columns = {
        table: [column["name"] for column in inspector.get_columns(table)]
        for table in before_columns
    }
    assert after_columns["demo_scenario_states"] == before_columns["demo_scenario_states"] + [
        "real_v1_instruction_id",
        "real_v2_instruction_id",
        "real_attempt_id",
    ]
    assert all(
        after_columns[table] == before_columns[table]
        for table in before_columns
        if table != "demo_scenario_states"
    )
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == HEAD_REVISION
    engine.dispose()

    _downgrade(monkeypatch, database_path, DEMO_PREVIOUS_HEAD_REVISION)
    engine = create_engine(database_url)
    assert set(inspect(engine).get_table_names()) == before_tables
    engine.dispose()

    _upgrade(monkeypatch, database_path, "head")
    engine = create_engine(database_url)
    assert "demo_scenario_states" in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == HEAD_REVISION
    engine.dispose()
