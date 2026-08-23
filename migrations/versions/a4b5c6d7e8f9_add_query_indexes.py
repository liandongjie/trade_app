"""add query indexes

Revision ID: a4b5c6d7e8f9
Revises: f3a4b5c6d7e8
Create Date: 2026-08-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4b5c6d7e8f9"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_instructions_account_status_generated",
        "trade_instructions",
        ["account_id", "status", "generated_at"],
    )
    op.create_index(
        "ix_instructions_active_generated",
        "trade_instructions",
        ["generated_at"],
        sqlite_where=sa.text("replaced_by_id IS NULL"),
        postgresql_where=sa.text("replaced_by_id IS NULL"),
    )
    op.create_index(
        "ix_signals_strategy_status_time",
        "strategy_signals",
        ["strategy_id", "status", "signal_time"],
    )


def downgrade() -> None:
    op.drop_index("ix_signals_strategy_status_time", table_name="strategy_signals")
    op.drop_index("ix_instructions_active_generated", table_name="trade_instructions")
    op.drop_index("ix_instructions_account_status_generated", table_name="trade_instructions")
