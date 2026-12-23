"""Suggested budget limits, surplus-to-goal suggestions, push alerts and provider consent ids.

Revision ID: e5b9d2a7c310
Revises: d8a3f1c6e420
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e5b9d2a7c310"
down_revision: Union[str, None] = "d8a3f1c6e420"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("budgets") as batch:
        batch.add_column(
            sa.Column("limit_source", sa.String(length=10), server_default="manual", nullable=False)
        )
        batch.add_column(sa.Column("limit_reason", sa.String(length=400), nullable=True))
        batch.create_check_constraint(
            "ck_budgets_limit_source", "limit_source IN ('manual', 'suggested')"
        )

    with op.batch_alter_table("provider_connections") as batch:
        batch.add_column(sa.Column("external_reference", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("external_status", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("consent_url", sa.String(length=500), nullable=True))

    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("pushed_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "surplus_suggestions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("surplus_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('suggested', 'accepted', 'dismissed', 'expired')",
            name="ck_surplus_suggestions_status",
        ),
        sa.CheckConstraint("surplus_amount >= 0", name="ck_surplus_suggestions_amount"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_surplus_suggestions_user_created", "surplus_suggestions", ["user_id", "created_at"]
    )

    op.create_table(
        "surplus_suggestion_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("suggestion_id", sa.Uuid(), nullable=False),
        sa.Column("goal_id", sa.Uuid(), nullable=True),
        sa.Column("goal_name", sa.String(length=120), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("suggested_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("accepted_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("contribution_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("suggested_amount > 0", name="ck_surplus_items_suggested_positive"),
        sa.CheckConstraint(
            "accepted_amount IS NULL OR accepted_amount >= 0",
            name="ck_surplus_items_accepted_nonnegative",
        ),
        sa.ForeignKeyConstraint(["suggestion_id"], ["surplus_suggestions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["goal_id"], ["savings_goals.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["contribution_id"], ["savings_contributions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_surplus_suggestion_items_suggestion_id", "surplus_suggestion_items", ["suggestion_id"]
    )
    op.create_index("ix_surplus_suggestion_items_goal_id", "surplus_suggestion_items", ["goal_id"])

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint", sa.String(length=1000), nullable=False),
        sa.Column("p256dh", sa.String(length=200), nullable=False),
        sa.Column("auth", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])

    op.create_table(
        "alert_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("bill_reminders", sa.Boolean(), nullable=False),
        sa.Column("shortfall_warnings", sa.Boolean(), nullable=False),
        sa.Column("budget_overruns", sa.Boolean(), nullable=False),
        sa.Column("goal_milestones", sa.Boolean(), nullable=False),
        sa.Column("other_insights", sa.Boolean(), nullable=False),
        sa.Column("push_enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("alert_preferences")
    op.drop_index("ix_push_subscriptions_user_id", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")
    op.drop_index("ix_surplus_suggestion_items_goal_id", table_name="surplus_suggestion_items")
    op.drop_index("ix_surplus_suggestion_items_suggestion_id", table_name="surplus_suggestion_items")
    op.drop_table("surplus_suggestion_items")
    op.drop_index("ix_surplus_suggestions_user_created", table_name="surplus_suggestions")
    op.drop_table("surplus_suggestions")
    with op.batch_alter_table("notifications") as batch:
        batch.drop_column("pushed_at")
    with op.batch_alter_table("provider_connections") as batch:
        batch.drop_column("consent_url")
        batch.drop_column("external_status")
        batch.drop_column("external_reference")
    with op.batch_alter_table("budgets") as batch:
        batch.drop_constraint("ck_budgets_limit_source", type_="check")
        batch.drop_column("limit_reason")
        batch.drop_column("limit_source")
