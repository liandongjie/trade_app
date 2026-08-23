"""link demo scenario rebuild to real instruction rows

Revision ID: b6c7d8e9f0a1
Revises: a4b5c6d7e8f9
Create Date: 2026-08-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6c7d8e9f0a1"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("demo_scenario_states") as batch_op:
        batch_op.add_column(sa.Column("real_v1_instruction_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("real_v2_instruction_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("real_attempt_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("demo_scenario_states") as batch_op:
        batch_op.drop_column("real_attempt_id")
        batch_op.drop_column("real_v2_instruction_id")
        batch_op.drop_column("real_v1_instruction_id")
