"""Make the open-provider-connection index partial on PostgreSQL.

The original migration declared the partial condition only for SQLite, so on
PostgreSQL the index covered every row and a disconnected sandbox connection
blocked reconnecting. SQLite already has the partial index; this is a no-op
there.

Revision ID: b6e1c4d8f203
Revises: 91d2e8a4c631
Create Date: 2026-12-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b6e1c4d8f203"
down_revision: Union[str, None] = "91d2e8a4c631"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "uq_provider_connections_user_provider_open"
OPEN_STATUSES = "status IN ('pending', 'active')"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.drop_index(INDEX_NAME, table_name="provider_connections")
    op.create_index(
        INDEX_NAME,
        "provider_connections",
        ["user_id", "provider_id"],
        unique=True,
        postgresql_where=sa.text(OPEN_STATUSES),
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.drop_index(INDEX_NAME, table_name="provider_connections")
    op.create_index(
        INDEX_NAME,
        "provider_connections",
        ["user_id", "provider_id"],
        unique=True,
    )
