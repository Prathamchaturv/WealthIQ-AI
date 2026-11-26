import asyncio
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient
import pytest

from app.db.session import SessionLocal
from app.models import Notification, SavingsContribution
from app.services.reminders import run_reminder_cycle
import app.main as main_module

FRONTEND_ORIGIN = "http://localhost:5173"


def register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Insights User",
            "email": email,
            "password": "secure-insights-password",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text


def create_account(client: TestClient, opening_balance: str = "5000.00") -> dict:
    response = client.post(
        "/api/accounts",
        json={
            "display_name": "Everyday",
            "institution_name": "Local Bank",
            "account_type": "savings",
            "opening_balance": opening_balance,
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_transaction(
    client: TestClient,
    account_id: str,
    *,
    name: str,
    amount: str,
    occurred_on: date,
    category_id: str | None,
) -> dict:
    response = client.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "category_id": category_id,
            "amount": amount,
            "direction": "expense",
            "description": name,
            "merchant": name,
            "occurred_at": datetime.combine(
                occurred_on, time(hour=10), timezone.utc
            ).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_insights_use_spending_budgets_bills_and_forecasted_balance(
    client: TestClient,
) -> None:
    register(client, "insights-owner@example.com")
    account = create_account(client)
    categories = {
        category["name"]: category
        for category in client.get("/api/categories").json()
    }
    today = datetime.now(timezone.utc).date()
    previous_month = today.replace(day=1) - timedelta(days=1)
    create_transaction(
        client,
        account["id"],
        name="Dining prior month",
        amount="1000.00",
        occurred_on=previous_month.replace(day=min(15, previous_month.day)),
        category_id=categories["Food & Dining"]["id"],
    )
    create_transaction(
        client,
        account["id"],
        name="Dining this month",
        amount="1800.00",
        occurred_on=today - timedelta(days=2),
        category_id=categories["Food & Dining"]["id"],
    )
    create_transaction(
        client,
        account["id"],
        name="Groceries this month",
        amount="5000.00",
        occurred_on=today - timedelta(days=1),
        category_id=categories["Groceries"]["id"],
    )
    budget = client.post(
        "/api/budgets",
        json={
            "category_id": categories["Food & Dining"]["id"],
            "amount": "1000.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert budget.status_code == 201, budget.text
    overdue_bill = client.post(
        "/api/recurring-bills",
        json={
            "category_id": categories["Utilities"]["id"],
            "name": "Electricity",
            "amount": "250.00",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (today - timedelta(days=1)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert overdue_bill.status_code == 201, overdue_bill.text
    upcoming_bill = client.post(
        "/api/recurring-bills",
        json={
            "category_id": categories["Utilities"]["id"],
            "name": "Annual service",
            "amount": "3000.00",
            "currency": "INR",
            "frequency": "yearly",
            "due_date": (today + timedelta(days=2)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert upcoming_bill.status_code == 201, upcoming_bill.text

    response = client.get("/api/insights")
    assert response.status_code == 200, response.text
    insights = response.json()
    assert any(item["insight_type"] == "spending_trend" for item in insights)
    budget_warning = next(
        item for item in insights if item["insight_type"] == "budget_warning"
    )
    assert budget_warning["supporting_data"]["category"] == "Food & Dining"
    assert Decimal(budget_warning["supporting_data"]["spent"]) == Decimal("1800.00")
    assert Decimal(budget_warning["supporting_data"]["percentage_used"]) == Decimal("180.0")
    assert any(
        item["insight_type"] == "bill_risk"
        and item["supporting_data"]["bill"] == "Electricity"
        for item in insights
    )
    cashflow_warning = next(
        item
        for item in insights
        if item["title"] == "Upcoming bills may exceed projected funds"
    )
    assert Decimal(cashflow_warning["supporting_data"]["upcoming_bill_total"]) == Decimal(
        "3000.00"
    )
    assert cashflow_warning["currency"] == "INR"
    assert all(item["created_at"] and item["suggested_action"] for item in insights)
    trend = next(item for item in insights if item["insight_type"] == "spending_trend")
    assert Decimal(trend["supporting_data"]["increase"]) == Decimal("800.00")


def test_goal_pacing_insight_uses_contribution_history(client: TestClient) -> None:
    register(client, "goal-insight@example.com")
    today = datetime.now(timezone.utc).date()
    goal = client.post(
        "/api/savings-goals",
        json={
            "name": "Education fund",
            "target_amount": "10000.00",
            "current_amount": "1000.00",
            "currency": "INR",
            "target_date": (today + timedelta(days=90)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert goal.status_code == 201, goal.text
    contribution = client.post(
        f"/api/savings-goals/{goal.json()['id']}/contributions",
        json={"amount": "500.00", "note": "Monthly contribution"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert contribution.status_code == 201, contribution.text

    with SessionLocal() as db:
        contributions = list(
            db.query(SavingsContribution)
            .filter(SavingsContribution.goal_id == UUID(goal.json()["id"]))
            .order_by(SavingsContribution.contributed_at.asc())
        )
        contributions[0].contributed_at = datetime.combine(
            today - timedelta(days=90), time(hour=10), timezone.utc
        )
        contributions[1].contributed_at = datetime.combine(
            today - timedelta(days=30), time(hour=10), timezone.utc
        )
        db.commit()

    insights = client.get("/api/insights").json()
    pacing = next(item for item in insights if item["insight_type"] == "goal_pacing")
    assert "below target pace" in pacing["title"]
    assert Decimal(pacing["supporting_data"]["needed_monthly_contribution"]) > Decimal(
        pacing["supporting_data"]["actual_monthly_contribution"]
    )


def test_empty_financial_history_has_no_generated_insights(client: TestClient) -> None:
    register(client, "empty-insights@example.com")
    assert client.get("/api/insights").json() == []


def test_notification_scheduling_is_persistent_idempotent_and_user_scoped(
    client: TestClient,
) -> None:
    register(client, "notification-owner@example.com")
    categories = {
        category["name"]: category
        for category in client.get("/api/categories").json()
    }
    today = datetime.now(timezone.utc).date()
    bill = client.post(
        "/api/recurring-bills",
        json={
            "category_id": categories["Subscriptions"]["id"],
            "name": "Music plan",
            "amount": "299.00",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (today + timedelta(days=2)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert bill.status_code == 201, bill.text
    goal = client.post(
        "/api/savings-goals",
        json={
            "name": "Emergency fund",
            "target_amount": "1000.00",
            "current_amount": "500.00",
            "currency": "INR",
            "target_date": None,
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert goal.status_code == 201, goal.text

    with SessionLocal() as db:
        first_count = run_reminder_cycle(db, today=today)
        second_count = run_reminder_cycle(db, today=today)
        assert first_count > 0
        assert second_count == 0
        records = list(db.query(Notification).all())
        assert len({record.event_key for record in records}) == len(records)

    listing = client.get("/api/notifications")
    assert listing.status_code == 200, listing.text
    assert listing.json()["unread_count"] == len(listing.json()["items"])
    due_reminder = next(
        item for item in listing.json()["items"] if item["title"] == "Music plan is due soon"
    )
    marked = client.patch(
        f"/api/notifications/{due_reminder['id']}/read",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["is_read"] is True
    assert client.get("/api/notifications/unread-count").json()["unread_count"] == (
        listing.json()["unread_count"] - 1
    )

    mark_all = client.post(
        "/api/notifications/read-all",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert mark_all.status_code == 200
    assert mark_all.json()["unread_count"] == 0

    client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    register(client, "notification-other@example.com")
    assert client.get("/api/notifications").json()["items"] == []
    assert client.patch(
        f"/api/notifications/{due_reminder['id']}/read",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 404


def test_overdue_bill_reminder_is_created_once_per_due_date(
    client: TestClient,
) -> None:
    register(client, "overdue-reminder@example.com")
    categories = {
        category["name"]: category
        for category in client.get("/api/categories").json()
    }
    today = datetime.now(timezone.utc).date()
    response = client.post(
        "/api/recurring-bills",
        json={
            "category_id": categories["Utilities"]["id"],
            "name": "Water bill",
            "amount": "450.00",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (today - timedelta(days=2)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text

    with SessionLocal() as db:
        assert run_reminder_cycle(db, today=today) > 0
        assert run_reminder_cycle(db, today=today) == 0

    notifications = client.get("/api/notifications").json()["items"]
    overdue = [
        item for item in notifications if item["title"] == "Water bill is overdue"
    ]
    assert len(overdue) == 1
    assert "was due on" in overdue[0]["message"]


def test_background_scheduler_runs_a_reminder_cycle(monkeypatch) -> None:
    calls: list[bool] = []

    def run_cycle() -> None:
        calls.append(True)

    async def stop_after_first_cycle(_interval: int) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(main_module, "_run_reminder_cycle", run_cycle)
    monkeypatch.setattr(main_module.asyncio, "sleep", stop_after_first_cycle)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main_module._reminder_scheduler())
    assert calls == [True]
