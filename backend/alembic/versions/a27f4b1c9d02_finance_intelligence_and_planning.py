"""Add category learning metadata and planning fields.

Revision ID: a27f4b1c9d02
Revises: 91d54c6ef328
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a27f4b1c9d02"
down_revision: Union[str, None] = "91d54c6ef328"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column(
            "categorization_source",
            sa.String(length=12),
            server_default="legacy",
            nullable=False,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column("categorization_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
    )
    op.create_index(
        "ix_transactions_user_categorization_source",
        "transactions",
        ["user_id", "categorization_source"],
    )
    with op.batch_alter_table("user_categories") as batch_op:
        batch_op.drop_constraint("ck_user_categories_type", type_="check")
        batch_op.create_check_constraint(
            "ck_user_categories_type",
            "category_type IN ('income', 'expense', 'both')",
        )
    op.add_column(
        "recurring_bills",
        sa.Column("last_paid_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_budgets_user_category_month",
        "budgets",
        ["user_id", "category_id", "period_start", "currency"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_budgets_user_category_month", table_name="budgets")
    op.drop_column("recurring_bills", "last_paid_at")
    with op.batch_alter_table("user_categories") as batch_op:
        batch_op.drop_constraint("ck_user_categories_type", type_="check")
        batch_op.create_check_constraint(
            "ck_user_categories_type",
            "category_type IN ('income', 'expense')",
        )
    op.drop_index(
        "ix_transactions_user_categorization_source",
        table_name="transactions",
    )
    op.drop_column("transactions", "categorization_confidence")
    op.drop_column("transactions", "categorization_source")
