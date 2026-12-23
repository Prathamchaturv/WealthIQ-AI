from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import pywebpush
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import Notification, PushSubscription, RecurringBill, Transaction
from app.services.alerts import alert_type, related_page
from app.services.categorization import ensure_default_categories
from tests.test_twin import HEADERS, TODAY, seed_history, setup_user

SUBSCRIPTION = {
    "endpoint": "https://push.example.test/send/abc123",
    "expirationTime": None,
    "keys": {"p256dh": "B" * 87, "auth": "A" * 22},
}


@pytest.fixture
def push_keys(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "vapid_public_key", "public-test-key")
    monkeypatch.setattr(settings, "vapid_private_key", type(settings.jwt_secret_key)("private-test-key"))
    sent: list[dict] = []

    def fake_webpush(**kwargs):
        sent.append(kwargs)

    monkeypatch.setattr(pywebpush, "webpush", fake_webpush)
    return sent


def _add_bill(user_id, days_ahead: int = 2) -> None:
    with SessionLocal() as db:
        db.add(RecurringBill(user_id=user_id, name="City Power", amount=Decimal("1800.00"), currency="INR", frequency="monthly", due_date=TODAY + timedelta(days=days_ahead)))
        db.commit()


def _keys(user_id) -> list[str]:
    with SessionLocal() as db:
        return list(db.scalars(select(Notification.event_key).where(Notification.user_id == user_id)))


def test_alert_types_and_pages() -> None:
    assert alert_type("bill-reminder:x:2026-01-01") == "bill_reminders"
    assert alert_type("twin-shortfall:INR:2027-01") == "shortfall_warnings"
    assert alert_type("insight:budget:abc:2026-12:exceeded") == "budget_overruns"
    assert alert_type("goal-milestone:g:50") == "goal_milestones"
    assert alert_type("insight:money-leak:INR:swiggy:2026-12") == "other_insights"
    assert related_page("twin-shortfall:INR:2027-01") == "twin"
    assert related_page("insight:subscription-increase:INR:netflix:2026-12-01") == "bills"


def test_preferences_switch_alert_types_off(client: TestClient) -> None:
    user_id, _ = setup_user(client, "alerts-prefs@example.com")
    defaults = client.get("/api/alerts/preferences").json()
    assert defaults == {
        "bill_reminders": True,
        "shortfall_warnings": True,
        "budget_overruns": True,
        "goal_milestones": True,
        "other_insights": True,
        "push_enabled": False,
    }
    updated = client.patch("/api/alerts/preferences", json={"bill_reminders": False}, headers=HEADERS)
    assert updated.status_code == 200 and updated.json()["bill_reminders"] is False
    _add_bill(user_id)
    assert client.post("/api/alerts/check", headers=HEADERS).json()["created"] == 0
    assert _keys(user_id) == []

    client.patch("/api/alerts/preferences", json={"bill_reminders": True}, headers=HEADERS)
    assert client.post("/api/alerts/check", headers=HEADERS).json()["created"] == 1
    # The existing idempotency still holds: a second run adds nothing.
    assert client.post("/api/alerts/check", headers=HEADERS).json()["created"] == 0
    assert len(_keys(user_id)) == 1
    assert client.patch("/api/alerts/preferences", json={"nope": True}, headers=HEADERS).status_code == 422


def test_twin_shortfall_alert_is_created_once(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "alerts-shortfall@example.com", opening="2000.00")
    seed_history(user_id, account_id, days=120, salary=25000, rent=15000, daily_spend=700)
    first = client.post("/api/alerts/check", headers=HEADERS).json()
    shortfall = [key for key in _keys(user_id) if key.startswith("twin-shortfall:INR:")]
    assert first["created"] >= 1 and len(shortfall) == 1
    notifications = client.get("/api/notifications").json()["items"]
    alert = next(item for item in notifications if item["title"].startswith("Possible INR shortfall"))
    assert alert["related_page"] == "twin" and "simulated futures" in alert["message"]
    assert client.post("/api/alerts/check", headers=HEADERS).json()["created"] == 0

    client.patch("/api/alerts/preferences", json={"shortfall_warnings": False}, headers=HEADERS)
    with SessionLocal() as db:
        db.query(Notification).filter(Notification.user_id == user_id).delete()
        db.commit()
    client.post("/api/alerts/check", headers=HEADERS)
    assert not any(key.startswith("twin-shortfall") for key in _keys(user_id))


def test_push_is_sent_once_per_alert(client: TestClient, push_keys: list[dict]) -> None:
    user_id, _ = setup_user(client, "alerts-push@example.com")
    config = client.get("/api/alerts/push/config").json()
    assert config["available"] is True and config["public_key"] == "public-test-key"
    assert client.post("/api/alerts/push/test", headers=HEADERS).status_code == 409  # push not on yet

    subscribed = client.post("/api/alerts/push/subscribe", json=SUBSCRIPTION, headers=HEADERS)
    assert subscribed.status_code == 200 and subscribed.json()["subscriptions"] == 1
    assert client.get("/api/alerts/preferences").json()["push_enabled"] is True
    assert client.post("/api/alerts/push/subscribe", json={**SUBSCRIPTION, "endpoint": "http://insecure.test/x"}, headers=HEADERS).status_code == 422

    _add_bill(user_id)
    result = client.post("/api/alerts/check", headers=HEADERS).json()
    assert result == {"created": 1, "pushed": 1}
    [push] = push_keys
    assert push["subscription_info"]["endpoint"] == SUBSCRIPTION["endpoint"]
    assert push["vapid_private_key"] == "private-test-key"
    assert '"page": "bills"' in push["data"] and "City Power" in push["data"]

    assert client.post("/api/alerts/check", headers=HEADERS).json() == {"created": 0, "pushed": 0}
    assert len(push_keys) == 1

    test = client.post("/api/alerts/push/test", headers=HEADERS).json()
    assert test == {"created": 0, "pushed": 1}
    assert len(_keys(user_id)) == 1  # the test push is not stored as an alert


def test_gone_subscriptions_are_removed(client: TestClient, push_keys, monkeypatch) -> None:
    user_id, _ = setup_user(client, "alerts-gone@example.com")
    client.post("/api/alerts/push/subscribe", json=SUBSCRIPTION, headers=HEADERS)

    class Gone:
        status_code = 410

    def failing(**kwargs):
        raise pywebpush.WebPushException("gone", response=Gone())

    monkeypatch.setattr(pywebpush, "webpush", failing)
    _add_bill(user_id)
    assert client.post("/api/alerts/check", headers=HEADERS).json() == {"created": 1, "pushed": 0}
    with SessionLocal() as db:
        assert db.scalar(select(PushSubscription.id)) is None

    client.post("/api/alerts/push/subscribe", json=SUBSCRIPTION, headers=HEADERS)
    assert client.post("/api/alerts/push/unsubscribe", json={"endpoint": SUBSCRIPTION["endpoint"]}, headers=HEADERS).json()["subscriptions"] == 0


def test_push_needs_server_keys(client: TestClient) -> None:
    setup_user(client, "alerts-nokeys@example.com")
    config = client.get("/api/alerts/push/config").json()
    assert config["available"] is False and "VAPID" in config["message"]
    assert client.post("/api/alerts/push/subscribe", json=SUBSCRIPTION, headers=HEADERS).status_code == 409


def _spend(user_id, account_id, rows) -> None:
    with SessionLocal() as db:
        categories = {c.name: c.id for c in ensure_default_categories(db, user_id=user_id)}
        for days_ago, merchant, amount, category in rows:
            db.add(
                Transaction(
                    user_id=user_id,
                    financial_account_id=account_id,
                    category_id=categories[category],
                    amount=Decimal(amount),
                    currency="INR",
                    direction="expense",
                    description=f"UPI {merchant}",
                    merchant=merchant,
                    categorization_source="dictionary",
                    occurred_at=datetime.combine(TODAY - timedelta(days=days_ago), datetime.min.time(), timezone.utc) + timedelta(hours=12),
                )
            )
        db.commit()


def test_money_leak_and_subscription_price_increase_insights(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "insights-new@example.com")
    rows = [(day, "Swiggy", "320.00", "Food & Dining") for day in (1, 3, 6, 9, 12, 15, 19, 24)]
    rows += [(4, "Fresh Market", "6000.00", "Groceries"), (2, "Big Bazaar", "4000.00", "Shopping")]
    rows += [(days, "Netflix", "499.00", "Subscriptions") for days in (95, 65, 35)]
    rows += [(5, "Netflix", "649.00", "Subscriptions")]
    rows += [(70, "Gym", "1500.00", "Other"), (40, "Gym", "1500.00", "Other"), (10, "Gym", "1500.00", "Other")]
    _spend(user_id, account_id, rows)

    insights = {item["insight_type"]: item for item in client.get("/api/insights").json()}
    leak = insights["money_leak"]
    assert leak["title"] == "Small payments to Swiggy add up"
    assert leak["supporting_data"]["payments_last_30_days"] == 8
    assert leak["supporting_data"]["monthly_total"] == "2560.00"
    assert "INR 30,720.00 a year" in leak["description"]

    price = insights["subscription_price_increase"]
    assert price["title"] == "Netflix costs more than before"
    assert price["supporting_data"]["previous_amount"] == "499.00"
    assert price["supporting_data"]["new_amount"] == "649.00"
    assert price["supporting_data"]["extra_per_year"] == "1800.00"
    # The stable gym fee and one-off shopping are not flagged.
    flagged = [i["supporting_data"].get("merchant") for i in client.get("/api/insights").json()]
    assert "Gym" not in flagged and "Big Bazaar" not in flagged
