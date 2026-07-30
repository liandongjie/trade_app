"""add signal lifecycle

Revision ID: b7e4a9c2d613
Revises: 8a6c2f1d9b4e
Create Date: 2026-07-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7e4a9c2d613"
down_revision: Union[str, Sequence[str], None] = "8a6c2f1d9b4e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


signal_status = sa.Enum(
    "UPDATING",
    "AVAILABLE",
    "FAILED",
    name="signalstatus",
    native_enum=False,
    length=32,
)


def upgrade() -> None:
    with op.batch_alter_table("strategy_signals") as batch_op:
        batch_op.add_column(sa.Column("status", signal_status, nullable=True))
        batch_op.add_column(sa.Column("error_message", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("available_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(
        sa.text(
            "UPDATE strategy_signals "
            "SET status = 'AVAILABLE', available_at = created_at, updated_at = created_at"
        )
    )

    with op.batch_alter_table("strategy_signals") as batch_op:
        batch_op.alter_column("status", existing_type=signal_status, nullable=False)
        batch_op.alter_column(
            "updated_at", existing_type=sa.DateTime(timezone=True), nullable=False
        )


def downgrade() -> None:
    with op.batch_alter_table("strategy_signals") as batch_op:
        batch_op.drop_column("updated_at")
        batch_op.drop_column("available_at")
        batch_op.drop_column("error_message")
        batch_op.drop_column("status")
