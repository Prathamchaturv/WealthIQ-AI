"""Add user-owned provider connection records.

Revision ID: f08a5be9c21d
Revises: d3b8c2f71a40
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f08a5be9c21d"
down_revision: Union[str, None] = "d3b8c2f71a40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "provider_connections",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider_id", sa.String(length=40), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("connection_mode", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "connection_mode IN ('sandbox', 'live')",
            name="ck_provider_connections_mode",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'disconnected')",
            name="ck_provider_connections_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "id", name="uq_provider_connections_user_id_id"),
    )
    op.create_index(
        "ix_provider_connections_user_created_at",
        "provider_connections",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_provider_connections_user_id",
        "provider_connections",
        ["user_id"],
    )
    op.create_index(
        "uq_provider_connections_user_provider_open",
        "provider_connections",
        ["user_id", "provider_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('pending', 'active')"),
        postgresql_where=sa.text("status IN ('pending', 'active')"),
    )
    with op.batch_alter_table("financial_accounts") as batch_op:
        batch_op.add_column(sa.Column("provider_connection_id", sa.Uuid(as_uuid=True)))
        batch_op.create_foreign_key(
            "fk_financial_accounts_user_provider_connection",
            "provider_connections",
            ["user_id", "provider_connection_id"],
            ["user_id", "id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("financial_accounts") as batch_op:
        batch_op.drop_constraint(
            "fk_financial_accounts_user_provider_connection",
            type_="foreignkey",
        )
        batch_op.drop_column("provider_connection_id")
    op.drop_index(
        "uq_provider_connections_user_provider_open",
        table_name="provider_connections",
    )
    op.drop_index(
        "ix_provider_connections_user_id",
        table_name="provider_connections",
    )
    op.drop_index(
        "ix_provider_connections_user_created_at",
        table_name="provider_connections",
    )
    op.drop_table("provider_connections")
