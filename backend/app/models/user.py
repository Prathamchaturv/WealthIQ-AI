import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.financial import (
        AlertPreference,
        CategorizationFeedback,
        Budget,
        CounterpartyTag,
        FinancialAccount,
        MerchantLLMCache,
        Notification,
        ProviderConnection,
        PushSubscription,
        RecurringBill,
        SavingsContribution,
        SavingsGoal,
        SurplusSuggestion,
        Transaction,
        UserCategory,
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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

    financial_accounts: Mapped[list["FinancialAccount"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="accounts,provider_connection",
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="category,financial_account,transactions",
    )
    budgets: Mapped[list["Budget"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="budgets,category",
    )
    recurring_bills: Mapped[list["RecurringBill"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="category,recurring_bills",
    )
    savings_goals: Mapped[list["SavingsGoal"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    savings_contributions: Mapped[list["SavingsContribution"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="contributions,goal",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    provider_connections: Mapped[list["ProviderConnection"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    categories: Mapped[list["UserCategory"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    counterparty_tags: Mapped[list["CounterpartyTag"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="category",
    )
    merchant_llm_cache: Mapped[list["MerchantLLMCache"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    categorization_feedback: Mapped[list["CategorizationFeedback"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    surplus_suggestions: Mapped[list["SurplusSuggestion"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    push_subscriptions: Mapped[list["PushSubscription"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    alert_preference: Mapped["AlertPreference | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
