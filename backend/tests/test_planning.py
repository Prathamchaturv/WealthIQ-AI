from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.models import SavingsContribution

FRONTEND_ORIGIN = "http://localhost:5173"


def register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Planning User",
            "email": email,
            "password": "secure-planning-password",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text


def create_account(client: TestClient) -> dict:
    response = client.post(
        "/api/accounts",
        json={
            "display_name": "Everyday",
            "institution_name": "Local Bank",
            "account_type": "savings",
            "opening_balance": "1000.00",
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
    description: str,
    merchant: str | None,
    amount: str,
    direction: str = "expense",
    category_id: str | None = None,
    occurred_at: datetime | None = None,
) -> dict:
    response = client.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "category_id": category_id,
            "amount": amount,
            "direction": direction,
            "description": description,
            "merchant": merchant,
            "occurred_at": (occurred_at or datetime.now(timezone.utc)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_hybrid_categorization_and_manual_corrections_are_user_scoped(
    client: TestClient,
) -> None:
    register(client, "category-owner@example.com")
    account = create_account(client)
    categories = {
        category["name"]: category
        for category in client.get("/api/categories?category_type=expense").json()
    }
    assert {"Food & Dining", "Groceries", "Other"} <= categories.keys()

    transaction = create_transaction(
        client,
        account["id"],
        description="Takeaway dinner",
        merchant="Swiggy",
        amount="480.00",
    )
    assert transaction["category_name"] == "Food & Dining"
    assert transaction["categorization_source"] == "dictionary"
    assert "Swiggy" in transaction["categorization_reason"]
    assert Decimal(transaction["categorization_confidence"]) > Decimal("0.90")

    corrected = client.patch(
        f"/api/transactions/{transaction['id']}",
        json={"category_id": categories["Groceries"]["id"]},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert corrected.status_code == 200
    assert corrected.json()["categorization_source"] == "manual"
    assert Decimal(corrected.json()["categorization_confidence"]) == Decimal("1.0000")

    learned = create_transaction(
        client,
        account["id"],
        description="Weekend order",
        merchant="Swiggy",
        amount="520.00",
        occurred_at=datetime.now(timezone.utc) + timedelta(seconds=2),
    )
    assert learned["category_name"] == "Groceries"
    assert learned["categorization_source"] == "correction"
    assert learned["needs_review"] is False

    client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    register(client, "category-other@example.com")
    other_account = create_account(client)
    other_user = create_transaction(
        client,
        other_account["id"],
        description="Takeaway dinner",
        merchant="Swiggy",
        amount="480.00",
    )
    assert other_user["category_name"] == "Food & Dining"

    prediction = client.post(
        "/api/categorization/predict",
        json={
            "description": "zxqv random purchase",
            "merchant": None,
            "direction": "expense",
        },
    )
    assert prediction.status_code == 200
    assert prediction.json()["confidence"] is not None


def test_monthly_budgets_calculate_actual_spend_and_warnings(
    client: TestClient,
) -> None:
    register(client, "budget-owner@example.com")
    account = create_account(client)
    categories = {
        category["name"]: category
        for category in client.get("/api/categories?category_type=expense").json()
    }
    groceries_id = categories["Groceries"]["id"]
    create_transaction(
        client,
        account["id"],
        description="Pantry items",
        merchant="Local grocer",
        amount="80.00",
        category_id=groceries_id,
    )

    created = client.post(
        "/api/budgets",
        json={"category_id": groceries_id, "amount": "100.00", "currency": "INR"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert created.status_code == 201, created.text
    assert Decimal(created.json()["spent"]) == Decimal("80.00")
    assert Decimal(created.json()["remaining"]) == Decimal("20.00")
    assert created.json()["warning_level"] == "approaching"

    duplicate = client.post(
        "/api/budgets",
        json={"category_id": groceries_id, "amount": "200.00", "currency": "INR"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert duplicate.status_code == 409

    updated = client.patch(
        f"/api/budgets/{created.json()['id']}",
        json={"amount": "70.00"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert updated.status_code == 200
    assert Decimal(updated.json()["percentage_used"]) > Decimal("100")
    assert updated.json()["warning_level"] == "exceeded"
    assert client.get("/api/budgets").json()[0]["id"] == created.json()["id"]

    client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    register(client, "budget-other@example.com")
    assert client.get("/api/budgets").json() == []
    assert client.delete(
        f"/api/budgets/{created.json()['id']}",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 404


def test_recurring_detection_confirmation_and_paid_date_advance(
    client: TestClient,
) -> None:
    register(client, "bill-owner@example.com")
    account = create_account(client)
    category = next(
        item
        for item in client.get("/api/categories?category_type=expense").json()
        if item["name"] == "Subscriptions"
    )
    for year, month, day in ((2026, 9, 26), (2026, 10, 26), (2026, 11, 26)):
        create_transaction(
            client,
            account["id"],
            description="Fiber monthly plan",
            merchant="FiberNet",
            amount="999.00",
            category_id=category["id"],
            occurred_at=datetime(year, month, day, 9, tzinfo=timezone.utc),
        )

    detected = client.get("/api/recurring-bills/detected")
    assert detected.status_code == 200, detected.text
    candidate = next(item for item in detected.json() if item["merchant"] == "FiberNet")
    assert candidate["frequency"] == "monthly"
    assert candidate["occurrence_count"] == 3
    assert candidate["next_due_date"] == "2026-12-26"

    confirmed = client.post(
        "/api/recurring-bills",
        json={
            "name": candidate["merchant"],
            "amount": candidate["amount"],
            "currency": candidate["currency"],
            "frequency": candidate["frequency"],
            "due_date": candidate["next_due_date"],
            "category_id": candidate["category_id"],
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert confirmed.status_code == 201, confirmed.text
    bill_id = confirmed.json()["id"]
    marked = client.post(
        f"/api/recurring-bills/{bill_id}/paid",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["last_paid_at"]
    assert marked.json()["due_date"] == "2027-01-26"

    updated = client.patch(
        f"/api/recurring-bills/{bill_id}",
        json={"frequency": "quarterly", "due_date": "2027-04-26"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert updated.status_code == 200
    assert updated.json()["frequency"] == "quarterly"
    assert client.get("/api/recurring-bills").json()[0]["id"] == bill_id
    assert client.delete(
        f"/api/recurring-bills/{bill_id}",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 204
    assert client.get("/api/recurring-bills").json() == []


def test_goal_contributions_persist_and_completion_estimate_needs_history(
    client: TestClient,
) -> None:
    register(client, "goal-owner@example.com")
    created = client.post(
        "/api/savings-goals",
        json={
            "name": "Emergency reserve",
            "target_amount": "1000.00",
            "current_amount": "250.00",
            "currency": "INR",
            "target_date": "2027-12-31",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert created.status_code == 201, created.text
    assert Decimal(created.json()["current_amount"]) == Decimal("250.00")
    assert created.json()["estimated_completion_date"] is None

    contribution = client.post(
        f"/api/savings-goals/{created.json()['id']}/contributions",
        json={"amount": "250.00", "note": "Monthly savings"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert contribution.status_code == 201, contribution.text
    assert Decimal(contribution.json()["current_amount"]) == Decimal("500.00")
    assert Decimal(contribution.json()["progress_percentage"]) == Decimal("50.00")

    with SessionLocal() as db:
        items = list(
            db.query(SavingsContribution)
            .filter(SavingsContribution.goal_id == UUID(created.json()["id"]))
            .order_by(SavingsContribution.contributed_at.asc())
        )
        items[0].contributed_at = datetime.now(timezone.utc) - timedelta(days=30)
        db.commit()

    persisted = client.get("/api/savings-goals").json()[0]
    assert persisted["contribution_count"] == 2
    assert persisted["estimated_completion_date"] is not None
    assert len(client.get(f"/api/savings-goals/{created.json()['id']}/contributions").json()) == 2

    edited = client.patch(
        f"/api/savings-goals/{created.json()['id']}",
        json={"name": "Emergency fund", "target_amount": "1200.00"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert edited.status_code == 200
    assert edited.json()["name"] == "Emergency fund"
    assert client.delete(
        f"/api/savings-goals/{created.json()['id']}",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 204
    assert client.get("/api/savings-goals").json() == []


def test_dashboard_range_includes_persisted_planning_data(client: TestClient) -> None:
    register(client, "dashboard-planning@example.com")
    account = create_account(client)
    categories = {
        category["name"]: category
        for category in client.get("/api/categories?category_type=expense").json()
    }
    now = datetime.now(timezone.utc)
    create_transaction(
        client,
        account["id"],
        description="Earlier income",
        merchant="Employer",
        amount="100.00",
        direction="income",
        occurred_at=now - timedelta(days=60),
    )
    create_transaction(
        client,
        account["id"],
        description="Current income",
        merchant="Employer",
        amount="500.00",
        direction="income",
        occurred_at=now - timedelta(days=1),
    )
    create_transaction(
        client,
        account["id"],
        description="Groceries",
        merchant="Market",
        amount="100.00",
        category_id=categories["Groceries"]["id"],
        occurred_at=now - timedelta(days=1),
    )
    budget = client.post(
        "/api/budgets",
        json={
            "category_id": categories["Groceries"]["id"],
            "amount": "200.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert budget.status_code == 201
    goal = client.post(
        "/api/savings-goals",
        json={"name": "Trip", "target_amount": "2000", "currency": "INR"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert goal.status_code == 201
    bill = client.post(
        "/api/recurring-bills",
        json={
            "name": "Internet",
            "amount": "800",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (date.today() + timedelta(days=5)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert bill.status_code == 201
    overdue_bill = client.post(
        "/api/recurring-bills",
        json={
            "name": "Past due bill",
            "amount": "300",
            "currency": "INR",
            "frequency": "monthly",
            "due_date": (date.today() - timedelta(days=2)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert overdue_bill.status_code == 201

    query = f"?date_from={(now - timedelta(days=5)).date().isoformat()}&date_to={now.date().isoformat()}"
    summary = client.get(f"/api/dashboard/summary{query}")
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert Decimal(data["monthly_income"]) == Decimal("500.00")
    assert Decimal(data["monthly_expenses"]) == Decimal("100.00")
    assert len(data["cash_flow"]) == 1
    assert data["budget_progress"][0]["category"] == "Groceries"
    assert data["budget_progress"][0]["warning_level"] == "normal"
    assert [bill["name"] for bill in data["upcoming_bills"]] == ["Internet"]
    assert Decimal(data["monthly_recurring_total"]) == Decimal("1100.00")
    assert data["savings_goals"][0]["name"] == "Trip"
