"""Add idempotency keys to in-app notifications.

Revision ID: d3b8c2f71a40
Revises: a27f4b1c9d02
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3b8c2f71a40"
down_revision: Union[str, None] = "a27f4b1c9d02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("event_key", sa.String(length=180), nullable=True),
    )
    op.create_index(
        "uq_notifications_user_event_key",
        "notifications",
        ["user_id", "event_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_notifications_user_event_key",
        table_name="notifications",
    )
    op.drop_column("notifications", "event_key")
