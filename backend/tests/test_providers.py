from datetime import datetime
from decimal import Decimal

from fastapi.testclient import TestClient

FRONTEND_ORIGIN = "http://localhost:5173"


def register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Provider User",
            "email": email,
            "password": "secure-provider-password",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text


def test_provider_catalog_labels_sandbox_and_disables_live_integration(
    client: TestClient,
) -> None:
    register(client, "provider-catalog@example.com")
    response = client.get("/api/providers")
    assert response.status_code == 200, response.text
    catalog = response.json()
    providers = {provider["provider_id"]: provider for provider in catalog["providers"]}
    assert providers["csv_import"]["available"] is True
    assert providers["csv_import"]["bank_connection"] is False
    assert providers["demo_sandbox"]["mode"] == "sandbox"
    assert providers["demo_sandbox"]["bank_connection"] is False
    assert catalog["real_provider_available"] is False
    assert "India" in catalog["real_provider_note"]
    assert client.get("/api/providers").status_code == 200


def test_demo_provider_import_refresh_disconnect_and_financial_integration(
    client: TestClient,
) -> None:
    register(client, "provider-owner@example.com")
    connected = client.post(
        "/api/providers/demo-sandbox/connect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert connected.status_code == 201, connected.text
    result = connected.json()
    connection = result["connection"]
    assert connection["connection_mode"] == "sandbox"
    assert connection["status"] == "active"
    assert connection["account_count"] == 1
    assert result["imported_count"] == 6
    assert result["duplicate_count"] == 0
    assert client.get("/api/demo-data/status").json() == {
        "eligible": False,
        "demo_data_loaded": False,
    }

    accounts = client.get("/api/accounts").json()
    assert len(accounts) == 1
    account = accounts[0]
    assert account["institution_name"] == "WealthIQ Sandbox Bank"
    assert Decimal(account["current_balance"]) == Decimal("93990.00")

    transactions = client.get("/api/transactions?page_size=100").json()["items"]
    assert len(transactions) == 6
    assert all(transaction["source"] == "demo" for transaction in transactions)
    income = sum(
        (Decimal(item["amount"]) for item in transactions if item["direction"] == "income"),
        Decimal("0"),
    )
    expenses = sum(
        (Decimal(item["amount"]) for item in transactions if item["direction"] == "expense"),
        Decimal("0"),
    )
    assert Decimal(account["opening_balance"]) + income - expenses == Decimal(
        account["current_balance"]
    )

    summary = client.get("/api/dashboard/summary?currency=INR").json()
    assert Decimal(summary["total_balance"]) == Decimal(account["current_balance"])
    current_month_transactions = [
        item
        for item in transactions
        if datetime.fromisoformat(item["occurred_at"].replace("Z", "+00:00")).strftime(
            "%B %Y"
        )
        == summary["month_label"]
    ]
    assert Decimal(summary["monthly_income"]) == sum(
        (
            Decimal(item["amount"])
            for item in current_month_transactions
            if item["direction"] == "income"
        ),
        Decimal("0"),
    )
    assert Decimal(summary["monthly_expenses"]) == sum(
        (
            Decimal(item["amount"])
            for item in current_month_transactions
            if item["direction"] == "expense"
        ),
        Decimal("0"),
    )

    categories = {
        category["name"]: category
        for category in client.get("/api/categories").json()
    }
    budget = client.post(
        "/api/budgets",
        json={
            "category_id": categories["Food & Dining"]["id"],
            "amount": "2000.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert budget.status_code == 201, budget.text
    assert Decimal(budget.json()["spent"]) == Decimal("1250.00")

    dinner = next(item for item in transactions if item["description"] == "Dinner with friends")
    before_forecast = client.get("/api/forecasts/cash-flow?horizon=30d&currency=INR").json()
    updated = client.patch(
        f"/api/transactions/{dinner['id']}",
        json={"amount": "5250.00"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert updated.status_code == 200, updated.text
    after_forecast = client.get("/api/forecasts/cash-flow?horizon=30d&currency=INR").json()
    assert after_forecast["expected_expenses"] != before_forecast["expected_expenses"]

    updated_budget = client.get("/api/budgets?currency=INR").json()[0]
    assert Decimal(updated_budget["spent"]) == Decimal("5250.00")
    insights = client.get("/api/insights").json()
    assert any(
        item["insight_type"] == "budget_warning"
        and item["supporting_data"]["category"] == "Food & Dining"
        for item in insights
    )

    refreshed = client.post(
        f"/api/providers/connections/{connection['id']}/refresh",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["imported_count"] == 0
    assert refreshed.json()["duplicate_count"] == 6
    assert client.get("/api/transactions?page_size=100").json()["total"] == 6
    refreshed_dinner = next(
        item
        for item in client.get("/api/transactions?page_size=100").json()["items"]
        if item["description"] == "Dinner with friends"
    )
    assert Decimal(refreshed_dinner["amount"]) == Decimal("5250.00")

    disconnected = client.post(
        f"/api/providers/connections/{connection['id']}/disconnect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json()["status"] == "disconnected"
    assert client.get("/api/accounts").json()[0]["is_active"] is False
    assert client.get("/api/transactions?page_size=100").json()["total"] == 6

    client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    register(client, "provider-other@example.com")
    assert client.get("/api/providers/connections").json() == []
    assert client.post(
        f"/api/providers/connections/{connection['id']}/disconnect",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 404


def test_demo_provider_connection_records_are_owned_and_persisted(
    client: TestClient,
) -> None:
    register(client, "provider-persistence@example.com")
    connected = client.post(
        "/api/providers/demo-sandbox/connect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert connected.status_code == 201, connected.text
    connection_id = connected.json()["connection"]["id"]
    listed = client.get("/api/providers/connections")
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["id"] == connection_id
    assert listed.json()[0]["last_synced_at"] is not None
    duplicate = client.post(
        "/api/providers/demo-sandbox/connect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert duplicate.status_code == 409


def test_demo_provider_can_reconnect_after_disconnect(client: TestClient) -> None:
    register(client, "provider-reconnect@example.com")
    first = client.post(
        "/api/providers/demo-sandbox/connect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert first.status_code == 201, first.text
    disconnected = client.post(
        f"/api/providers/connections/{first.json()['connection']['id']}/disconnect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert disconnected.status_code == 200, disconnected.text

    second = client.post(
        "/api/providers/demo-sandbox/connect",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert second.status_code == 201, second.text
    statuses = sorted(item["status"] for item in client.get("/api/providers/connections").json())
    assert statuses == ["active", "disconnected"]
