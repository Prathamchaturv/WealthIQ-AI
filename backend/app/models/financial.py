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
    Integer,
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
    # Provider-side identifiers, e.g. a Setu consent id, its last known status and approval URL.
    external_reference: Mapped[str | None] = mapped_column(String(120))
    external_status: Mapped[str | None] = mapped_column(String(20))
    consent_url: Mapped[str | None] = mapped_column(String(500))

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
        Index(
            "ix_transactions_user_categorization_source",
            "user_id",
            "categorization_source",
        ),
        Index("ix_transactions_user_needs_review", "user_id", "needs_review"),
        Index("ix_transactions_user_counterparty_key", "user_id", "counterparty_key"),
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
    categorization_reason: Mapped[str | None] = mapped_column(String(200))
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    counterparty_key: Mapped[str | None] = mapped_column(String(120))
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
        CheckConstraint(
            "limit_source IN ('manual', 'suggested')", name="ck_budgets_limit_source"
        ),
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
    # "manual" limits are never changed by suggestions unless the user applies one.
    limit_source: Mapped[str] = mapped_column(
        String(10), nullable=False, default="manual", server_default="manual"
    )
    limit_reason: Mapped[str | None] = mapped_column(String(400))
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
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="notifications")


class CounterpartyTag(Base):
    """The user's answer to "Who is this person?" for one counterparty."""

    __tablename__ = "counterparty_tags"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "category_id"],
            ["user_categories.user_id", "user_categories.id"],
            ondelete="RESTRICT",
            name="fk_counterparty_tags_user_category",
        ),
        CheckConstraint(
            "relationship IN ('friend', 'family', 'landlord', 'maid', 'tutor', 'other')",
            name="ck_counterparty_tags_relationship",
        ),
        UniqueConstraint("user_id", "counterparty_key", name="uq_counterparty_tags_user_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    counterparty_key: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    relation: Mapped[str] = mapped_column("relationship", String(20), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="counterparty_tags")
    category: Mapped[UserCategory | None] = relationship(
        foreign_keys=[user_id, category_id], overlaps="user"
    )


class MerchantLLMCache(Base):
    """Cached LLM category answers for unknown merchant names, per user."""

    __tablename__ = "merchant_llm_cache"
    __table_args__ = (
        UniqueConstraint("user_id", "merchant_key", name="uq_merchant_llm_cache_user_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    merchant_key: Mapped[str] = mapped_column(String(120), nullable=False)
    category_name: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(60), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="merchant_llm_cache")


class CategorizationFeedback(Base):
    """What the categorizer guessed and what the user chose, each time the user checks one.

    These rows are the only source of measured accuracy on the user's real data.
    """

    __tablename__ = "categorization_feedback"
    __table_args__ = (
        CheckConstraint(
            "context IN ('review', 'spot_check', 'edit')",
            name="ck_categorization_feedback_context",
        ),
        Index("ix_categorization_feedback_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), index=True
    )
    context: Mapped[str] = mapped_column(String(12), nullable=False)
    predicted_category: Mapped[str | None] = mapped_column(String(80))
    predicted_source: Mapped[str] = mapped_column(String(12), nullable=False)
    predicted_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    was_needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    chosen_category: Mapped[str] = mapped_column(String(80), nullable=False)
    counterparty_key: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="categorization_feedback")


class SurplusSuggestion(Base):
    """A suggested split of surplus cash across savings goals, and what the user did with it.

    Accepting records contributions in WealthIQ only; no money is moved.
    """

    __tablename__ = "surplus_suggestions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('suggested', 'accepted', 'dismissed', 'expired')",
            name="ck_surplus_suggestions_status",
        ),
        CheckConstraint("surplus_amount >= 0", name="ck_surplus_suggestions_amount"),
        Index("ix_surplus_suggestions_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    surplus_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="suggested")
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="surplus_suggestions")
    items: Mapped[list["SurplusSuggestionItem"]] = relationship(
        back_populates="suggestion",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SurplusSuggestionItem.position",
    )


class SurplusSuggestionItem(Base):
    __tablename__ = "surplus_suggestion_items"
    __table_args__ = (
        CheckConstraint("suggested_amount > 0", name="ck_surplus_items_suggested_positive"),
        CheckConstraint(
            "accepted_amount IS NULL OR accepted_amount >= 0",
            name="ck_surplus_items_accepted_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    suggestion_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("surplus_suggestions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("savings_goals.id", ondelete="SET NULL"), index=True
    )
    goal_name: Mapped[str] = mapped_column(String(120), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suggested_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    accepted_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    contribution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("savings_contributions.id", ondelete="SET NULL")
    )

    suggestion: Mapped[SurplusSuggestion] = relationship(back_populates="items")


class PushSubscription(Base):
    """A browser Web Push subscription (one per browser/device)."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    endpoint: Mapped[str] = mapped_column(String(1000), nullable=False)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    user: Mapped["User"] = relationship(back_populates="push_subscriptions")


class AlertPreference(Base):
    """Which alert types the user wants, and whether to send them as browser push."""

    __tablename__ = "alert_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    bill_reminders: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    shortfall_warnings: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    budget_overruns: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    goal_milestones: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    other_insights: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    push_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="alert_preference")
