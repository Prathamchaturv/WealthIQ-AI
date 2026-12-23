"""Alert preferences and browser push delivery.

Notifications are created once per event key (see reminders.py), so a push is sent at
most once per notification: only for rows created in this cycle, and only if
``pushed_at`` is still empty.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AlertPreference, Notification, PushSubscription

logger = logging.getLogger(__name__)

ALERT_TYPES = ("bill_reminders", "shortfall_warnings", "budget_overruns", "goal_milestones", "other_insights")
MAX_PUSH_FAILURES = 5


def alert_type(event_key: str) -> str:
    """Which preference controls a notification, from its event key."""
    key = event_key.removeprefix("insight:")
    if key.startswith(("bill-reminder:", "bill-overdue:", "bill:")):
        return "bill_reminders"
    if key.startswith(("twin-shortfall:", "cashflow-negative:", "bill-cashflow:")):
        return "shortfall_warnings"
    if key.startswith("budget:"):
        return "budget_overruns"
    if key.startswith(("goal-milestone:", "goal-pacing:")):
        return "goal_milestones"
    return "other_insights"


def related_page(event_key: str | None) -> str:
    """The app page a notification links to."""
    key = event_key or ""
    if key.startswith(("bill-reminder:", "bill-overdue:")):
        return "bills"
    if key.startswith("goal-milestone:"):
        return "goals"
    if key.startswith("twin-shortfall:"):
        return "twin"
    if key.startswith("insight:"):
        insight_id = key.removeprefix("insight:")
        if insight_id.startswith("budget:"):
            return "budgets"
        if insight_id.startswith(("bill:", "subscription-review:", "subscription-increase:")):
            return "bills"
        if insight_id.startswith(("cashflow-negative:", "bill-cashflow:")):
            return "forecasts"
        if insight_id.startswith("goal-pacing:"):
            return "goals"
        if insight_id.startswith(("spending:", "money-leak:")):
            return "transactions"
    return "insights"


def get_preferences(db: Session, *, user_id: UUID) -> AlertPreference:
    """The stored preferences, or the defaults (everything on, push off) without saving them."""
    preference = db.get(AlertPreference, user_id)
    if preference is None:
        preference = AlertPreference(
            user_id=user_id,
            bill_reminders=True,
            shortfall_warnings=True,
            budget_overruns=True,
            goal_milestones=True,
            other_insights=True,
            push_enabled=False,
        )
    return preference


def wants(preference: AlertPreference, event_key: str) -> bool:
    return bool(getattr(preference, alert_type(event_key)))


def push_configured() -> bool:
    settings = get_settings()
    return bool(settings.vapid_public_key and settings.vapid_private_key)


@dataclass
class PushResult:
    sent: int = 0
    failed: int = 0
    removed: int = 0


def _payload(notification: Notification, related_page: str | None) -> str:
    return json.dumps(
        {
            "title": notification.title,
            "body": notification.message,
            "tag": notification.event_key or str(notification.id),
            "page": related_page or "overview",
        }
    )


def send_push(
    db: Session,
    *,
    user_id: UUID,
    notifications: list[Notification],
    sender=None,
) -> PushResult:
    """Push each notification to every subscribed browser of the user, once."""
    result = PushResult()
    settings = get_settings()
    if not notifications or not push_configured():
        return result
    preference = get_preferences(db, user_id=user_id)
    if not preference.push_enabled:
        return result
    subscriptions = list(db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)))
    if not subscriptions:
        return result
    if sender is None:
        from pywebpush import webpush as sender  # imported lazily: optional at runtime
    from pywebpush import WebPushException

    now = datetime.now(timezone.utc)
    for notification in notifications:
        if notification.pushed_at is not None:
            continue
        delivered = False
        for subscription in subscriptions:
            if subscription.id is None or subscription in db.deleted:
                continue
            try:
                sender(
                    subscription_info={
                        "endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                    },
                    data=_payload(notification, related_page(notification.event_key)),
                    vapid_private_key=settings.vapid_private_key.get_secret_value(),
                    vapid_claims={"sub": settings.vapid_subject},
                    ttl=24 * 3600,
                    timeout=10,
                )
            except WebPushException as error:
                status = getattr(error.response, "status_code", None)
                result.failed += 1
                subscription.failure_count += 1
                # 404/410 mean the browser dropped the subscription.
                if status in (404, 410) or subscription.failure_count >= MAX_PUSH_FAILURES:
                    db.delete(subscription)
                    result.removed += 1
                logger.warning("Push to a subscription failed with status %s", status)
                continue
            except Exception:  # network errors must not break the reminder cycle
                result.failed += 1
                subscription.failure_count += 1
                logger.exception("Push delivery failed")
                continue
            subscription.failure_count = 0
            subscription.last_success_at = now
            delivered = True
            result.sent += 1
        if delivered:
            notification.pushed_at = now
    db.commit()
    return result
