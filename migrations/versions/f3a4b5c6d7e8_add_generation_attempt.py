"""add generation attempt

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-08-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


attempt_status = sa.Enum(
    "PENDING", "SUCCEEDED", "FAILED",
    name="generationattemptstatus",
    native_enum=False,
    length=16,
)


def upgrade() -> None:
    op.create_table(
        "basket_generation_attempts",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("signal_id", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("config_version", sa.Integer(), nullable=True),
        sa.Column("input_snapshot", sa.JSON(), nullable=False),
        sa.Column("status", attempt_status, nullable=False),
        sa.Column("instruction_id", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["trade_accounts.id"]),
        sa.ForeignKeyConstraint(["instruction_id"], ["trade_instructions.instruction_id"]),
        sa.ForeignKeyConstraint(["signal_id"], ["strategy_signals.id"]),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategies.id"]),
        sa.UniqueConstraint("request_id", name="uq_generation_attempt_request_id"),
    )
    op.create_index(
        "ix_basket_generation_attempts_strategy_id",
        "basket_generation_attempts",
        ["strategy_id"],
    )
    op.create_index(
        "ix_basket_generation_attempts_signal_id",
        "basket_generation_attempts",
        ["signal_id"],
    )
    op.create_index(
        "ix_basket_generation_attempts_account_id",
        "basket_generation_attempts",
        ["account_id"],
    )
    op.create_index(
        "ix_basket_generation_attempts_status",
        "basket_generation_attempts",
        ["status"],
    )


def downgrade() -> None:
    op.drop_table("basket_generation_attempts")
