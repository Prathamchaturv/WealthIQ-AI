import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.user import User


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ProviderConnection(Base):
    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_provider_connections_user_id_id"),
        CheckConstraint(
            "connection_mode IN ('sandbox', 'live')",
            name="ck_provider_connections_mode",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'disconnected')",
            name="ck_provider_connections_status",
        ),
        Index("ix_provider_connections_user_created_at", "user_id", "created_at"),
        Index(
            "uq_provider_connections_user_provider_open",
            "user_id",
            "provider_id",
            unique=True,
            sqlite_where=text("status IN ('pending', 'active')"),
            postgresql_where=text("status IN ('pending', 'active')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider_id: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    connection_mode: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="provider_connections")
    accounts: Mapped[list["FinancialAccount"]] = relationship(
        back_populates="provider_connection"
    )


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_financial_accounts_user_id_id"),
        CheckConstraint("balance >= 0", name="ck_financial_accounts_balance_nonnegative"),
        ForeignKeyConstraint(
            ["user_id", "provider_connection_id"],
            ["provider_connections.user_id", "provider_connections.id"],
            ondelete="RESTRICT",
            name="fk_financial_accounts_user_provider_connection",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    institution_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    opening_balance: Mapped[Decimal] = mapped_column(
        "balance", Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    last_four: Mapped[str | None] = mapped_column(String(4))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(
        back_populates="financial_accounts",
        overlaps="accounts,provider_connection",
    )
    provider_connection: Mapped[ProviderConnection | None] = relationship(
        back_populates="accounts",
        foreign_keys=[user_id, provider_connection_id],
        overlaps="user",
    )
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="financial_account")


class UserCategory(Base):
    __tablename__ = "user_categories"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_user_categories_user_id_id"),
        UniqueConstraint("user_id", "name", name="uq_user_categories_user_id_name"),
        CheckConstraint(
            "category_type IN ('income', 'expense', 'both')",
            name="ck_user_categories_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    category_type: Mapped[str] = mapped_column(String(10), nullable=False, default="expense")
    color: Mapped[str | None] = mapped_column(String(7))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="categories")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="category", overlaps="financial_account,transactions,user"
    )
    budgets: Mapped[list["Budget"]] = relationship(
        back_populates="category", overlaps="user"
    )
    recurring_bills: Mapped[list["RecurringBill"]] = relationship(
        back_populates="category", overlaps="user"
    )


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "financial_account_id"],
            ["financial_accounts.user_id", "financial_accounts.id"],
            ondelete="RESTRICT",
            name="fk_transactions_user_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["user_categories.user_id", "user_categories.id"],
            ondelete="RESTRICT",
            name="fk_transactions_user_category",
        ),
        CheckConstraint("amount >= 0", name="ck_transactions_amount_nonnegative"),
        CheckConstraint("direction IN ('income', 'expense')", name="ck_transactions_direction"),
        Index("ix_transactions_user_occurred_at", "user_id", "occurred_at"),
        Index("uq_transactions_user_fingerprint", "user_id", "fingerprint", unique=True),
            Index(
                "uq_transactions_user_account_provider_id",
                "user_id",
                "financial_account_id",
                "provider_transaction_id",
                unique=True,
            ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    financial_account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    description: Mapped[str] = mapped_column(String(160), nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    is_recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    provider_transaction_id: Mapped[str | None] = mapped_column(String(255))
    categorization_source: Mapped[str] = mapped_column(
        String(12), nullable=False, default="manual", server_default="legacy"
    )
    categorization_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="transactions", overlaps="transactions")
    financial_account: Mapped[FinancialAccount | None] = relationship(
        back_populates="transactions",
        foreign_keys=[user_id, financial_account_id],
        overlaps="category,transactions,user",
    )
    category: Mapped[UserCategory | None] = relationship(
        back_populates="transactions",
        foreign_keys=[user_id, category_id],
        overlaps="financial_account,transactions,user",
    )


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["user_categories.user_id", "user_categories.id"],
            ondelete="RESTRICT",
            name="fk_budgets_user_category",
        ),
        CheckConstraint("amount >= 0", name="ck_budgets_amount_nonnegative"),
        CheckConstraint("period_end > period_start", name="ck_budgets_period"),
        Index("ix_budgets_user_period", "user_id", "period_start", "period_end"),
        Index(
            "uq_budgets_user_category_month",
            "user_id",
            "category_id",
            "period_start",
            "currency",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="budgets", overlaps="budgets")
    category: Mapped[UserCategory | None] = relationship(
        back_populates="budgets",
        foreign_keys=[user_id, category_id],
        overlaps="user",
    )


class RecurringBill(Base):
    __tablename__ = "recurring_bills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["user_categories.user_id", "user_categories.id"],
            ondelete="RESTRICT",
            name="fk_recurring_bills_user_category",
        ),
        CheckConstraint("amount > 0", name="ck_recurring_bills_amount_positive"),
        CheckConstraint(
            "frequency IN ('weekly', 'monthly', 'quarterly', 'yearly')",
            name="ck_recurring_bills_frequency",
        ),
        Index("ix_recurring_bills_user_due_date", "user_id", "due_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    frequency: Mapped[str] = mapped_column(String(12), nullable=False, default="monthly")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(
        back_populates="recurring_bills", overlaps="recurring_bills"
    )
    category: Mapped[UserCategory | None] = relationship(
        back_populates="recurring_bills",
        foreign_keys=[user_id, category_id],
        overlaps="user",
    )


class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_savings_goals_user_id_id"),
        CheckConstraint("target_amount > 0", name="ck_savings_goals_target_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    target_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="savings_goals")
    contributions: Mapped[list["SavingsContribution"]] = relationship(
        back_populates="goal",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="user",
    )


class SavingsContribution(Base):
    __tablename__ = "savings_contributions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "goal_id"],
            ["savings_goals.user_id", "savings_goals.id"],
            ondelete="CASCADE",
            name="fk_savings_contributions_user_goal",
        ),
        CheckConstraint("amount > 0", name="ck_savings_contributions_amount_positive"),
        Index("ix_savings_contributions_user_date", "user_id", "contributed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    contributed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    user: Mapped["User"] = relationship(
        back_populates="savings_contributions", overlaps="contributions,goal"
    )
    goal: Mapped[SavingsGoal] = relationship(back_populates="contributions", overlaps="user")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('info', 'warning', 'success')",
            name="ck_notifications_type",
        ),
        Index("ix_notifications_user_created_at", "user_id", "created_at"),
        Index(
            "uq_notifications_user_event_key",
            "user_id",
            "event_key",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    notification_type: Mapped[str] = mapped_column(String(10), nullable=False, default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    event_key: Mapped[str | None] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="notifications")
