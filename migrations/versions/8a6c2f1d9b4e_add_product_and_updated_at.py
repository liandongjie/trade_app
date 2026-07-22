"""add product fields and instruction updated time

Revision ID: 8a6c2f1d9b4e
Revises: 241d0e5dd115
Create Date: 2026-07-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a6c2f1d9b4e"
down_revision: Union[str, Sequence[str], None] = "241d0e5dd115"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLite 通过 batch 模式重建表来收紧非空约束，避免依赖不支持的 ALTER COLUMN。
    with op.batch_alter_table("trade_accounts") as batch_op:
        batch_op.add_column(sa.Column("product_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("product_name", sa.String(length=128), nullable=True))
    with op.batch_alter_table("trade_instructions") as batch_op:
        batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(
        sa.text(
            "UPDATE trade_accounts "
            "SET product_id = id, product_name = name "
            "WHERE product_id IS NULL OR product_name IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE trade_instructions "
            "SET updated_at = generated_at "
            "WHERE updated_at IS NULL"
        )
    )

    with op.batch_alter_table("trade_accounts") as batch_op:
        batch_op.alter_column(
            "product_id", existing_type=sa.String(length=64), nullable=False
        )
        batch_op.alter_column(
            "product_name", existing_type=sa.String(length=128), nullable=False
        )
    with op.batch_alter_table("trade_instructions") as batch_op:
        batch_op.alter_column(
            "updated_at", existing_type=sa.DateTime(timezone=True), nullable=False
        )


def downgrade() -> None:
    with op.batch_alter_table("trade_instructions") as batch_op:
        batch_op.drop_column("updated_at")
    with op.batch_alter_table("trade_accounts") as batch_op:
        batch_op.drop_column("product_name")
        batch_op.drop_column("product_id")
