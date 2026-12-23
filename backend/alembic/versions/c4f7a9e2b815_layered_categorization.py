"""Layered categorization: explanations, review queue, person tags and LLM cache.

Revision ID: c4f7a9e2b815
Revises: b6e1c4d8f203
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c4f7a9e2b815"
down_revision: Union[str, None] = "b6e1c4d8f203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.add_column(sa.Column("categorization_reason", sa.String(length=200), nullable=True))
        batch_op.add_column(
            sa.Column("needs_review", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(sa.Column("counterparty_key", sa.String(length=120), nullable=True))
    op.create_index(
        "ix_transactions_user_needs_review", "transactions", ["user_id", "needs_review"]
    )
    op.create_index(
        "ix_transactions_user_counterparty_key", "transactions", ["user_id", "counterparty_key"]
    )

    op.create_table(
        "counterparty_tags",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("counterparty_key", sa.String(length=120), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("relationship", sa.String(length=20), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "relationship IN ('friend', 'family', 'landlord', 'maid', 'tutor', 'other')",
            name="ck_counterparty_tags_relationship",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["user_categories.user_id", "user_categories.id"],
            name="fk_counterparty_tags_user_category",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "counterparty_key", name="uq_counterparty_tags_user_key"),
    )
    op.create_index("ix_counterparty_tags_user_id", "counterparty_tags", ["user_id"])

    op.create_table(
        "merchant_llm_cache",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("merchant_key", sa.String(length=120), nullable=False),
        sa.Column("category_name", sa.String(length=80), nullable=True),
        sa.Column("model", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "merchant_key", name="uq_merchant_llm_cache_user_key"),
    )
    op.create_index("ix_merchant_llm_cache_user_id", "merchant_llm_cache", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_merchant_llm_cache_user_id", table_name="merchant_llm_cache")
    op.drop_table("merchant_llm_cache")
    op.drop_index("ix_counterparty_tags_user_id", table_name="counterparty_tags")
    op.drop_table("counterparty_tags")
    op.drop_index("ix_transactions_user_counterparty_key", table_name="transactions")
    op.drop_index("ix_transactions_user_needs_review", table_name="transactions")
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.drop_column("counterparty_key")
        batch_op.drop_column("needs_review")
        batch_op.drop_column("categorization_reason")
