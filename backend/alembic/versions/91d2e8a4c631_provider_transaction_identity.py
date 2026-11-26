"""Persist provider transaction identifiers for idempotent syncs.

Revision ID: 91d2e8a4c631
Revises: f08a5be9c21d
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "91d2e8a4c631"
down_revision: Union[str, None] = "f08a5be9c21d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.add_column(sa.Column("provider_transaction_id", sa.String(length=255)))
        batch_op.create_index(
            "uq_transactions_user_account_provider_id",
            ["user_id", "financial_account_id", "provider_transaction_id"],
            unique=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.drop_index("uq_transactions_user_account_provider_id")
        batch_op.drop_column("provider_transaction_id")
