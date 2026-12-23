"""Categorization feedback: the guess and the user's choice, for measured accuracy.

Revision ID: d8a3f1c6e420
Revises: c4f7a9e2b815
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d8a3f1c6e420"
down_revision: Union[str, None] = "c4f7a9e2b815"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "categorization_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("context", sa.String(length=12), nullable=False),
        sa.Column("predicted_category", sa.String(length=80), nullable=True),
        sa.Column("predicted_source", sa.String(length=12), nullable=False),
        sa.Column("predicted_confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("was_needs_review", sa.Boolean(), nullable=False),
        sa.Column("chosen_category", sa.String(length=80), nullable=False),
        sa.Column("counterparty_key", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "context IN ('review', 'spot_check', 'edit')",
            name="ck_categorization_feedback_context",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_categorization_feedback_user_created",
        "categorization_feedback",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_categorization_feedback_transaction_id",
        "categorization_feedback",
        ["transaction_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_categorization_feedback_transaction_id", table_name="categorization_feedback")
    op.drop_index("ix_categorization_feedback_user_created", table_name="categorization_feedback")
    op.drop_table("categorization_feedback")
