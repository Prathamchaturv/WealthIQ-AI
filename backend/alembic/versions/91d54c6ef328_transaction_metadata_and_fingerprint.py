"""Add transaction metadata and duplicate fingerprint support.

Revision ID: 91d54c6ef328
Revises: 4521776b0817
Create Date: 2026-11-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "91d54c6ef328"
down_revision: Union[str, None] = "4521776b0817"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "source",
            sa.String(length=20),
            server_default="manual",
            nullable=False,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "is_recurring",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_transactions_user_fingerprint",
        "transactions",
        ["user_id", "fingerprint"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_transactions_user_fingerprint", table_name="transactions")
    op.drop_column("transactions", "fingerprint")
    op.drop_column("transactions", "is_recurring")
    op.drop_column("transactions", "source")
    op.drop_column("transactions", "notes")
