from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.services.reminders import run_reminder_cycle

FRONTEND_ORIGIN = "http://localhost:5173"
EMAIL = "phase8-flow@example.com"
PASSWORD = "phase8-flow-password-long-enough"


def test_complete_financial_flow_persists_after_logout_and_login(
    client: TestClient,
) -> None:
    for path in (
        "/api/accounts",
        "/api/transactions",
        "/api/budgets",
        "/api/recurring-bills",
        "/api/savings-goals",
        "/api/forecasts/cash-flow",
        "/api/insights",
        "/api/notifications",
    ):
        assert client.get(path).status_code == 401

    registration = client.post(
        "/api/auth/register",
        json={
            "full_name": "Phase Eight Demo",
            "email": EMAIL,
            "password": PASSWORD,
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert registration.status_code == 201, registration.text
    assert "hashed_password" not in registration.json()

    account_response = client.post(
        "/api/accounts",
        json={
            "display_name": "Everyday account",
            "institution_name": "Local Demo Bank",
            "account_type": "savings",
            "opening_balance": "20000.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert account_response.status_code == 201, account_response.text
    account = account_response.json()

    today = datetime.now(timezone.utc).date()
    csv_content = (
        "Date,Description,Amount,Merchant\n"
        f"{today.isoformat()},Weekend dinner,-850.00,Swiggy\n"
        f"{today.isoformat()},Salary credit,95000.00,Acme Technologies\n"
    ).encode()
    form = {
        "date_column": "Date",
        "description_column": "Description",
        "amount_column": "Amount",
        "merchant_column": "Merchant",
        "account_id": account["id"],
        "date_order": "iso",
    }
    upload = {"file": ("phase8-statement.csv", csv_content, "text/csv")}
    validation = client.post(
        "/api/transactions/import/validate",
        data=form,
        files=upload,
    )
    assert validation.status_code == 200, validation.text
    assert validation.json()["valid_count"] == 2
    imported = client.post(
        "/api/transactions/import/commit",
        data=form,
        files=upload,
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported_count"] == 2

    transactions = client.get("/api/transactions?page_size=100").json()["items"]
    categorized = {item["merchant"]: item["category_name"] for item in transactions}
    assert categorized == {
        "Swiggy": "Food & Dining",
        "Acme Technologies": "Salary",
    }
    assert all(item["source"] == "csv" for item in transactions)

    categories = {
        item["name"]: item
        for item in client.get("/api/categories").json()
    }
    budget_response = client.post(
        "/api/budgets",
        json={
            "category_id": categories["Food & Dining"]["id"],
            "amount": "1000.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert budget_response.status_code == 201, budget_response.text
    assert Decimal(budget_response.json()["spent"]) == Decimal("850.00")

    bill_response = client.post(
        "/api/recurring-bills",
        json={
            "category_id": categories["Utilities"]["id"],
            "name": "Internet bill",
            "amount": "999.00",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (today + timedelta(days=1)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert bill_response.status_code == 201, bill_response.text

    goal_response = client.post(
        "/api/savings-goals",
        json={
            "name": "Emergency fund",
            "target_amount": "10000.00",
            "currency": "INR",
            "target_date": (today + timedelta(days=90)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert goal_response.status_code == 201, goal_response.text
    goal_id = goal_response.json()["id"]
    contribution = client.post(
        f"/api/savings-goals/{goal_id}/contributions",
        json={"amount": "1250.00", "note": "Monthly contribution"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert contribution.status_code == 201, contribution.text
    assert Decimal(contribution.json()["current_amount"]) == Decimal("1250.00")

    forecast = client.get("/api/forecasts/cash-flow?horizon=30d&currency=INR")
    assert forecast.status_code == 200, forecast.text
    assert len(forecast.json()["forecast"]) == 30
    assert Decimal(forecast.json()["expected_income"]) > Decimal("0.00")

    insights = client.get("/api/insights")
    assert insights.status_code == 200, insights.text
    assert any(item["insight_type"] == "budget_warning" for item in insights.json())
    assert any(item["insight_type"] == "bill_risk" for item in insights.json())

    user_id = UUID(registration.json()["id"])
    with SessionLocal() as db:
        assert run_reminder_cycle(db, today=today, user_id=user_id) > 0
    notifications = client.get("/api/notifications")
    assert notifications.status_code == 200, notifications.text
    due_notification = next(
        item
        for item in notifications.json()["items"]
        if item["title"] == "Internet bill is due soon"
    )
    assert due_notification["related_page"] == "bills"

    summary = client.get("/api/dashboard/summary?currency=INR").json()
    assert Decimal(summary["monthly_income"]) == Decimal("95000.00")
    assert Decimal(summary["monthly_expenses"]) == Decimal("850.00")

    logout = client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    assert logout.status_code == 204
    assert client.get("/api/accounts").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": PASSWORD},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert login.status_code == 200, login.text
    assert len(client.get("/api/accounts").json()) == 1
    assert client.get("/api/transactions?page_size=100").json()["total"] == 2
    assert len(client.get("/api/budgets").json()) == 1
    assert len(client.get("/api/recurring-bills").json()) == 1
    assert Decimal(client.get("/api/savings-goals").json()[0]["current_amount"]) == (
        Decimal("1250.00")
    )
    assert client.get("/api/notifications").json()["unread_count"] > 0
