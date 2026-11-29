from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from app.services.csv_import import MAX_CSV_BYTES

FRONTEND_ORIGIN = "http://localhost:5173"


def register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Finance User",
            "email": email,
            "password": "secure-finance-password",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201


def create_account(
    client: TestClient,
    *,
    name: str = "Daily Savings",
    opening_balance: str = "1000.00",
) -> dict:
    response = client.post(
        "/api/accounts",
        json={
            "display_name": name,
            "institution_name": "Demo Bank",
            "account_type": "savings",
            "opening_balance": opening_balance,
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def transaction_payload(account_id: str, **overrides: object) -> dict:
    payload: dict[str, object] = {
        "account_id": account_id,
        "amount": "125.50",
        "direction": "expense",
        "description": "Market purchase",
        "merchant": "Fresh Market",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    payload.update(overrides)
    return payload


def test_accounts_transactions_crud_and_derived_balance(client: TestClient) -> None:
    register(client, "finance-crud@example.com")
    account = create_account(client)

    income = client.post(
        "/api/transactions",
        json=transaction_payload(
            account["id"],
            amount="250.00",
            direction="income",
            description="Salary deposit",
            merchant="Acme",
        ),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    expense = client.post(
        "/api/transactions",
        json=transaction_payload(account["id"]),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert income.status_code == 201, income.text
    assert expense.status_code == 201, expense.text
    assert income.json()["account_name"] == "Daily Savings"
    assert income.json()["source"] == "manual"

    account_detail = client.get(f"/api/accounts/{account['id']}")
    assert account_detail.status_code == 200
    assert Decimal(account_detail.json()["current_balance"]) == Decimal("1124.50")
    assert len(account_detail.json()["transactions"]) == 2

    edited = client.patch(
        f"/api/transactions/{expense.json()['id']}",
        json={"amount": "75.50", "category_id": None},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert edited.status_code == 200, edited.text
    assert Decimal(client.get(f"/api/accounts/{account['id']}").json()["current_balance"]) == Decimal("1174.50")

    page = client.get("/api/transactions?page=1&page_size=1&direction=expense")
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["pages"] == 1
    assert Decimal(page.json()["expense_total"]) == Decimal("75.50")

    deleted = client.delete(
        f"/api/transactions/{expense.json()['id']}",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert deleted.status_code == 204
    assert Decimal(client.get(f"/api/accounts/{account['id']}").json()["current_balance"]) == Decimal("1250.00")

    delete_account = client.delete(
        f"/api/accounts/{account['id']}",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert delete_account.status_code == 409


def test_financial_records_are_isolated_between_users(client: TestClient) -> None:
    register(client, "finance-owner@example.com")
    account = create_account(client)
    client.post(
        "/api/auth/logout",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    register(client, "finance-other@example.com")

    assert client.get("/api/accounts").json() == []
    assert client.get(f"/api/accounts/{account['id']}").status_code == 404
    assert client.get("/api/transactions").json()["total"] == 0
    assert client.post(
        "/api/transactions",
        json=transaction_payload(account["id"]),
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 404


def test_duplicate_transactions_are_rejected(client: TestClient) -> None:
    register(client, "finance-duplicate@example.com")
    account = create_account(client)
    payload = transaction_payload(
        account["id"],
        occurred_at="2026-11-26T09:00:00Z",
    )

    assert client.post(
        "/api/transactions",
        json=payload,
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 201
    duplicate = client.post(
        "/api/transactions",
        json=payload,
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert duplicate.status_code == 409


def test_account_update_rejects_currency_changes_after_ledger_activity(
    client: TestClient,
) -> None:
    register(client, "finance-account-update@example.com")
    account = create_account(client)
    updated = client.patch(
        f"/api/accounts/{account['id']}",
        json={"display_name": "Main savings", "opening_balance": "1500.00"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Main savings"
    assert Decimal(updated.json()["current_balance"]) == Decimal("1500.00")

    client.post(
        "/api/transactions",
        json=transaction_payload(account["id"]),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    currency_change = client.patch(
        f"/api/accounts/{account['id']}",
        json={"currency": "USD"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert currency_change.status_code == 409
    assert client.patch(
        f"/api/accounts/{account['id']}",
        json={"opening_balance": None},
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 422


def test_transaction_filters_search_by_merchant_category_and_date(
    client: TestClient,
) -> None:
    register(client, "finance-filters@example.com")
    account = create_account(client)
    category_response = client.post(
        "/api/categories",
        json={"name": "Groceries", "category_type": "expense"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert category_response.status_code == 201
    category_id = category_response.json()["id"]

    for day, amount, description, merchant in (
        (20, "50.00", "Produce", "Market North"),
        (21, "20.00", "Coffee", "Coffee House"),
        (23, "80.00", "Pantry shop", "Market South"),
    ):
        response = client.post(
            "/api/transactions",
            json=transaction_payload(
                account["id"],
                category_id=category_id,
                amount=amount,
                description=description,
                merchant=merchant,
                occurred_at=f"2026-11-{day:02d}T12:00:00Z",
            ),
            headers={"Origin": FRONTEND_ORIGIN},
        )
        assert response.status_code == 201, response.text

    filtered = client.get(
        "/api/transactions"
        f"?search=market&account_id={account['id']}&category_id={category_id}"
        "&date_from=2026-11-20&date_to=2026-11-21&sort_by=amount&sort_order=asc"
    )
    assert filtered.status_code == 200, filtered.text
    body = filtered.json()
    assert body["total"] == 1
    assert body["items"][0]["merchant"] == "Market North"
    assert Decimal(body["items"][0]["amount"]) == Decimal("50.00")
    assert Decimal(body["expense_total"]) == Decimal("50.00")


def test_transaction_totals_do_not_combine_different_currencies(
    client: TestClient,
) -> None:
    register(client, "finance-currencies@example.com")
    inr_account = create_account(client, name="INR account")
    usd_response = client.post(
        "/api/accounts",
        json={
            "display_name": "USD account",
            "institution_name": "Global Bank",
            "account_type": "current",
            "opening_balance": "500.00",
            "currency": "USD",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert usd_response.status_code == 201
    usd_account = usd_response.json()
    for account, direction, amount, description in (
        (inr_account, "income", "100.00", "INR income"),
        (usd_account, "expense", "20.00", "USD expense"),
    ):
        response = client.post(
            "/api/transactions",
            json=transaction_payload(
                account["id"],
                direction=direction,
                amount=amount,
                description=description,
            ),
            headers={"Origin": FRONTEND_ORIGIN},
        )
        assert response.status_code == 201

    all_currencies = client.get("/api/transactions").json()
    assert all_currencies["income_total"] == "0.00"
    assert all_currencies["expense_total"] == "0.00"
    assert {
        row["currency"]: (row["income_total"], row["expense_total"])
        for row in all_currencies["currency_totals"]
    } == {
        "INR": ("100.00", "0.00"),
        "USD": ("0.00", "20.00"),
    }

    usd_page = client.get("/api/transactions?currency=USD").json()
    assert usd_page["total"] == 1
    assert usd_page["expense_total"] == "20.00"


def test_credit_card_balance_treats_expenses_as_amounts_owed(
    client: TestClient,
) -> None:
    register(client, "finance-credit-card@example.com")
    asset = create_account(
        client,
        name="Cash account",
        opening_balance="10000.00",
    )
    card_response = client.post(
        "/api/accounts",
        json={
            "display_name": "Travel card",
            "institution_name": "Card issuer",
            "account_type": "credit_card",
            "opening_balance": "2000.00",
            "currency": "INR",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    card = card_response.json()
    for direction, amount, description in (
        ("expense", "500.00", "Card purchase"),
        ("income", "100.00", "Card refund"),
    ):
        response = client.post(
            "/api/transactions",
            json=transaction_payload(
                card["id"],
                direction=direction,
                amount=amount,
                description=description,
            ),
            headers={"Origin": FRONTEND_ORIGIN},
        )
        assert response.status_code == 201

    account_detail = client.get(f"/api/accounts/{card['id']}").json()
    assert Decimal(account_detail["current_balance"]) == Decimal("2400.00")
    assert Decimal(client.get("/api/dashboard/summary").json()["total_balance"]) == Decimal("7600.00")
    assert Decimal(client.get(f"/api/accounts/{asset['id']}").json()["current_balance"]) == Decimal("10000.00")


def test_csv_import_validates_duplicates_and_imports_valid_rows(client: TestClient) -> None:
    register(client, "finance-csv@example.com")
    account = create_account(client)
    content = (
        "Date;Description;Amount;Type;Merchant;Category\n"
        "2026-11-20;Coffee shop;-250.50;expense;Cafe South;Dining\n"
        "2026-11-20;Coffee shop;-250.50;expense;Cafe South;Dining\n"
        "not-a-date;Invalid amount;abc;expense;Unknown;Dining\n"
    ).encode()
    form_data = {
        "date_column": "Date",
        "description_column": "Description",
        "amount_column": "Amount",
        "account_id": account["id"],
        "type_column": "Type",
        "merchant_column": "Merchant",
        "category_column": "Category",
        "date_order": "iso",
    }
    headers = {"Origin": FRONTEND_ORIGIN}

    inspection = client.post(
        "/api/transactions/import/inspect",
        files={"file": ("bank.csv", content, "text/csv")},
    )
    assert inspection.status_code == 200, inspection.text
    assert inspection.json()["delimiter"] == ";"
    assert inspection.json()["row_count"] == 3

    validation = client.post(
        "/api/transactions/import/validate",
        data=form_data,
        files={"file": ("bank.csv", content, "text/csv")},
    )
    assert validation.status_code == 200, validation.text
    result = validation.json()
    assert (result["valid_count"], result["duplicate_count"], result["invalid_count"]) == (1, 1, 1)
    assert result["invalid_rows"][0]["row_number"] == 4

    imported = client.post(
        "/api/transactions/import/commit",
        data=form_data,
        files={"file": ("bank.csv", content, "text/csv")},
        headers=headers,
    )
    assert imported.status_code == 200, imported.text
    assert imported.json() == {
        "imported_count": 1,
        "duplicate_count": 1,
        "invalid_count": 1,
    }
    repeated = client.post(
        "/api/transactions/import/commit",
        data=form_data,
        files={"file": ("bank.csv", content, "text/csv")},
        headers=headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["imported_count"] == 0
    assert repeated.json()["duplicate_count"] == 2
    page = client.get("/api/transactions")
    assert page.json()["total"] == 1
    assert page.json()["items"][0]["source"] == "csv"
    assert page.json()["items"][0]["category_name"] == "Dining"


def test_csv_supports_amount_sign_conventions(client: TestClient) -> None:
    register(client, "finance-csv-sign@example.com")
    account = create_account(client)
    content = (
        "Date,Description,Amount\n"
        "2026-11-20,Debit row,(1,250.00)\n"
        "2026-11-21,Credit row,₹2,500.00\n"
    ).encode()
    # Quote comma-grouped amounts as required by the CSV format.
    content = content.replace(b"(1,250.00)", b'"(1,250.00)"').replace(
        b"\xe2\x82\xb92,500.00", b'"\xe2\x82\xb92,500.00"'
    )
    response = client.post(
        "/api/transactions/import/validate",
        data={
            "date_column": "Date",
            "description_column": "Description",
            "amount_column": "Amount",
            "account_id": account["id"],
            "date_order": "iso",
        },
        files={"file": ("amounts.csv", content, "text/csv")},
    )
    assert response.status_code == 200, response.text
    previews = response.json()["valid_preview"]
    assert [(row["amount"], row["direction"]) for row in previews] == [
        ("1250.00", "expense"),
        ("2500.00", "income"),
    ]


def test_csv_import_supports_separate_debit_and_credit_columns(
    client: TestClient,
) -> None:
    register(client, "finance-csv-columns@example.com")
    account = create_account(client)
    content = (
        "Date,Description,Debit,Credit\n"
        "2026-11-20,Groceries,1250.00,\n"
        "2026-11-21,Salary,,92000.00\n"
    ).encode()
    response = client.post(
        "/api/transactions/import/validate",
        data={
            "date_column": "Date",
            "description_column": "Description",
            "account_id": account["id"],
            "debit_column": "Debit",
            "credit_column": "Credit",
            "date_order": "iso",
        },
        files={"file": ("statement.csv", content, "text/csv")},
    )
    assert response.status_code == 200, response.text
    previews = response.json()["valid_preview"]
    assert [(row["amount"], row["direction"]) for row in previews] == [
        ("1250.00", "expense"),
        ("92000.00", "income"),
    ]


def test_csv_inspect_rejects_uploads_over_the_size_limit(client: TestClient) -> None:
    register(client, "finance-csv-oversized@example.com")
    response = client.post(
        "/api/transactions/import/inspect",
        files={"file": ("large.csv", b"x" * (MAX_CSV_BYTES + 1), "text/csv")},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "CSV files must be 5 MB or smaller."


def test_demo_data_is_explicit_idempotent_and_user_scoped(client: TestClient) -> None:
    register(client, "finance-demo@example.com")
    assert client.get("/api/demo-data/status").json() == {
        "eligible": True,
        "demo_data_loaded": False,
    }
    seeded = client.post("/api/demo-data", headers={"Origin": FRONTEND_ORIGIN})
    assert seeded.status_code == 201, seeded.text
    result = seeded.json()
    assert result["account_count"] == 2
    assert result["transaction_count"] > 10
    assert result["budget_count"] == 3
    assert result["bill_count"] == 2
    assert result["goal_count"] == 1
    assert result["notification_count"] > 0
    assert client.get("/api/demo-data/status").json() == {
        "eligible": True,
        "demo_data_loaded": True,
    }
    summary = client.get("/api/dashboard/summary?currency=INR").json()
    assert summary["demo_mode"] is True
    assert float(summary["total_balance"]) > 0
    assert len(summary["recent_transactions"]) > 0
    assert len(client.get("/api/transactions?page_size=100").json()["items"]) == (
        result["transaction_count"]
    )
    budgets = client.get("/api/budgets?currency=INR").json()
    assert len(budgets) == result["budget_count"]
    assert any(item["warning_level"] == "approaching" for item in budgets)
    bills = client.get("/api/recurring-bills?currency=INR").json()
    assert len(bills) == result["bill_count"]
    goals = client.get("/api/savings-goals?currency=INR").json()
    assert len(goals) == result["goal_count"]
    assert float(goals[0]["current_amount"]) == 55000.0
    contributions = client.get(
        f"/api/savings-goals/{goals[0]['id']}/contributions"
    ).json()
    assert len(contributions) == 2
    forecast = client.get("/api/forecasts/cash-flow?horizon=30d&currency=INR")
    assert forecast.status_code == 200
    assert len(forecast.json()["forecast"]) == 30
    assert client.get("/api/insights").json()
    notifications = client.get("/api/notifications").json()
    assert notifications["items"]
    assert notifications["unread_count"] > 0
    assert client.post(
        "/api/demo-data",
        headers={"Origin": FRONTEND_ORIGIN},
    ).status_code == 409
    assert client.get("/api/dashboard/summary").status_code == 200
    client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    register(client, "finance-demo-other@example.com")
    assert client.get("/api/accounts").json() == []
    assert client.get("/api/demo-data/status").json() == {
        "eligible": True,
        "demo_data_loaded": False,
    }


def test_demo_data_reuses_existing_default_categories(client: TestClient) -> None:
    register(client, "finance-demo-categories@example.com")
    categories = client.get("/api/categories")
    assert categories.status_code == 200

    seeded = client.post("/api/demo-data", headers={"Origin": FRONTEND_ORIGIN})
    assert seeded.status_code == 201, seeded.text

    category_names = [
        category["name"] for category in client.get("/api/categories").json()
    ]
    assert len(category_names) == len(set(category_names))


def test_dashboard_calculations_use_transactions(client: TestClient) -> None:
    register(client, "finance-dashboard@example.com")
    account = create_account(client)
    now = datetime.now(timezone.utc).replace(day=5, hour=12, minute=0, second=0, microsecond=0)
    client.post(
        "/api/transactions",
        json=transaction_payload(
            account["id"],
            amount="200.00",
            direction="income",
            description="Current income",
            occurred_at=now.isoformat(),
        ),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    client.post(
        "/api/transactions",
        json=transaction_payload(
            account["id"],
            amount="50.00",
            direction="expense",
            description="Current expense",
            occurred_at=(now.replace(day=6)).isoformat(),
        ),
        headers={"Origin": FRONTEND_ORIGIN},
    )

    summary = client.get("/api/dashboard/summary")
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert Decimal(body["total_balance"]) == Decimal("1150.00")
    assert Decimal(body["monthly_income"]) == Decimal("200.00")
    assert Decimal(body["monthly_expenses"]) == Decimal("50.00")
    assert Decimal(body["savings_rate"]) == Decimal("75.00")
    assert body["recent_transactions"][0]["description"] == "Current expense"


def test_dashboard_date_to_allows_one_day_ahead_but_rejects_two(
    client: TestClient,
) -> None:
    register(client, "finance-dashboard-date-boundary@example.com")
    today = datetime.now(timezone.utc).date()

    accepted = client.get(
        "/api/dashboard/summary",
        params={
            "date_from": today.isoformat(),
            "date_to": (today + timedelta(days=1)).isoformat(),
        },
    )
    rejected = client.get(
        "/api/dashboard/summary",
        params={
            "date_from": today.isoformat(),
            "date_to": (today + timedelta(days=2)).isoformat(),
        },
    )

    assert accepted.status_code == 200, accepted.text
    assert rejected.status_code == 422
