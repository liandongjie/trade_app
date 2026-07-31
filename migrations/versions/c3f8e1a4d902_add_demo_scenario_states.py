"""add demo scenario states

Revision ID: c3f8e1a4d902
Revises: b7e4a9c2d613
Create Date: 2026-07-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3f8e1a4d902"
down_revision: Union[str, Sequence[str], None] = "b7e4a9c2d613"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


demo_scenario_step = sa.Enum(
    "V1_BASKET_EXECUTING",
    "V2_AVAILABLE",
    "CANCELLATION_REQUESTED",
    "CANCELLATION_PARTIAL",
    "CANCELLATION_COMPLETED",
    "ACCOUNT_REFRESHED",
    "REBUILD_SUCCEEDED",
    name="demoscenariostep",
    native_enum=False,
    length=32,
)


def upgrade() -> None:
    op.create_table(
        "demo_scenario_states",
        sa.Column("scenario_id", sa.String(length=64), nullable=False),
        sa.Column("current_step", demo_scenario_step, nullable=False),
        sa.Column("scenario_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scenario_version", sa.Integer(), nullable=False),
        sa.Column("row_revision", sa.Integer(), nullable=False),
        sa.Column("cancel_request_id", sa.String(length=128), nullable=True),
        sa.Column("cancel_actor_id", sa.String(length=128), nullable=True),
        sa.Column("rebuild_request_id", sa.String(length=128), nullable=True),
        sa.Column("rebuild_actor_id", sa.String(length=128), nullable=True),
        sa.Column("rebuild_reason", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("scenario_id"),
    )


def downgrade() -> None:
    op.drop_table("demo_scenario_states")
