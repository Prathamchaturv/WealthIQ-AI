from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.models import Transaction
from app.schemas.forecasting import CashFlowForecastResponse

FRONTEND_ORIGIN = "http://localhost:5173"


def register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Forecast User",
            "email": email,
            "password": "secure-forecast-password",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text


def create_account(client: TestClient, opening_balance: str = "1000.00") -> dict:
    response = client.post(
        "/api/accounts",
        json={
            "display_name": "Forecast account",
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
    description: str,
    amount: str,
    direction: str,
    occurred_at: datetime | None = None,
) -> dict:
    response = client.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "amount": amount,
            "direction": direction,
            "description": description,
            "occurred_at": (occurred_at or datetime.now(timezone.utc)).isoformat(),
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_forecast_requires_authentication_and_handles_empty_history(
    client: TestClient,
) -> None:
    assert client.get("/api/forecasts/cash-flow").status_code == 401
    register(client, "forecast-empty@example.com")
    create_account(client, "500.00")

    response = client.get("/api/forecasts/cash-flow?horizon=30d")
    assert response.status_code == 200, response.text
    forecast = CashFlowForecastResponse.model_validate(response.json())
    assert forecast.data_sufficiency == "limited"
    assert forecast.transaction_count == 0
    assert forecast.historical == []
    assert len(forecast.forecast) == 30
    assert forecast.expected_income == Decimal("0.00")
    assert forecast.expected_expenses == Decimal("0.00")
    assert forecast.expected_net_cash_flow == Decimal("0.00")
    assert forecast.current_balance == Decimal("500.00")
    assert forecast.projected_ending_balance == Decimal("500.00")
    assert forecast.data_sufficiency_warning


def test_small_history_uses_baseline_and_handles_negative_cash_flow(
    client: TestClient,
) -> None:
    register(client, "forecast-small@example.com")
    account = create_account(client)
    today = datetime.now(timezone.utc)
    create_transaction(
        client,
        account["id"],
        description="Small freelance payment",
        amount="90.00",
        direction="income",
        occurred_at=today - timedelta(hours=2),
    )
    create_transaction(
        client,
        account["id"],
        description="Small household expense",
        amount="130.00",
        direction="expense",
        occurred_at=today - timedelta(hours=1),
    )

    response = client.get("/api/forecasts/cash-flow")
    assert response.status_code == 200, response.text
    forecast = CashFlowForecastResponse.model_validate(response.json())
    assert forecast.data_sufficiency == "limited"
    assert forecast.method == "daily_moving_average"
    assert forecast.expected_income > Decimal("0")
    assert forecast.expected_expenses > forecast.expected_income
    assert forecast.expected_income == Decimal("90.00")
    assert forecast.expected_expenses == Decimal("130.00")
    assert forecast.expected_net_cash_flow < Decimal("0")
    assert forecast.projected_ending_balance < forecast.current_balance
    assert all(point.ending_balance is not None for point in forecast.forecast)

    monthly = client.get("/api/forecasts/cash-flow?horizon=3m")
    assert monthly.status_code == 200, monthly.text
    monthly_forecast = CashFlowForecastResponse.model_validate(monthly.json())
    assert monthly_forecast.expected_income > Decimal("270.00")
    assert monthly_forecast.expected_income < Decimal("280.00")
    assert monthly_forecast.data_sufficiency == "limited"


def test_normal_history_uses_weekday_and_monthly_statistical_baselines(
    client: TestClient,
) -> None:
    register(client, "forecast-normal@example.com")
    account = create_account(client)
    user_id = UUID(client.get("/api/auth/me").json()["id"])
    today = datetime.now(timezone.utc).date()
    transactions: list[Transaction] = []
    for offset in range(220):
        occurred_date = today - timedelta(days=offset)
        occurred_at = datetime.combine(
            occurred_date, time(hour=8), tzinfo=timezone.utc
        )
        transactions.append(
            Transaction(
                user_id=user_id,
                financial_account_id=UUID(account["id"]),
                amount=Decimal("100.00"),
                currency="INR",
                direction="expense",
                description=f"Daily expense {offset}",
                source="manual",
                is_recurring=False,
                fingerprint=f"forecast-expense-{offset}",
                categorization_source="legacy",
                occurred_at=occurred_at,
            )
        )
        if offset % 7 == 0:
            transactions.append(
                Transaction(
                    user_id=user_id,
                    financial_account_id=UUID(account["id"]),
                    amount=Decimal("1000.00"),
                    currency="INR",
                    direction="income",
                    description=f"Weekly income {offset}",
                    source="manual",
                    is_recurring=False,
                    fingerprint=f"forecast-income-{offset}",
                    categorization_source="legacy",
                    occurred_at=occurred_at + timedelta(minutes=1),
                )
            )
    with SessionLocal() as db:
        db.add_all(transactions)
        db.commit()

    daily = client.get("/api/forecasts/cash-flow?horizon=30d")
    assert daily.status_code == 200, daily.text
    daily_forecast = CashFlowForecastResponse.model_validate(daily.json())
    assert daily_forecast.data_sufficiency == "adequate"
    assert daily_forecast.method == "weekday_average"
    assert daily_forecast.expected_income > daily_forecast.expected_expenses
    assert daily_forecast.expected_net_cash_flow > Decimal("0")

    monthly = client.get("/api/forecasts/cash-flow?horizon=12m")
    assert monthly.status_code == 200, monthly.text
    monthly_forecast = CashFlowForecastResponse.model_validate(monthly.json())
    assert monthly_forecast.granularity == "month"
    assert monthly_forecast.method == "monthly_average"
    assert monthly_forecast.data_sufficiency == "adequate"
    assert len(monthly_forecast.forecast) == 12
    assert monthly_forecast.projected_ending_balance == (
        monthly_forecast.current_balance
        + monthly_forecast.expected_net_cash_flow
    )


def test_forecast_changes_when_a_transaction_amount_changes(
    client: TestClient,
) -> None:
    register(client, "forecast-update@example.com")
    account = create_account(client)
    transaction = create_transaction(
        client,
        account["id"],
        description="Consulting invoice",
        amount="300.00",
        direction="income",
    )

    before = client.get("/api/forecasts/cash-flow").json()
    updated = client.patch(
        f"/api/transactions/{transaction['id']}",
        json={"amount": "900.00"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert updated.status_code == 200, updated.text

    after = client.get("/api/forecasts/cash-flow").json()
    assert Decimal(after["expected_income"]) > Decimal(before["expected_income"])
    assert Decimal(after["projected_ending_balance"]) > Decimal(
        before["projected_ending_balance"]
    )


def test_forecast_rejects_unknown_horizons_and_currencies(client: TestClient) -> None:
    register(client, "forecast-validation@example.com")
    create_account(client)

    invalid_horizon = client.get("/api/forecasts/cash-flow?horizon=2y")
    assert invalid_horizon.status_code == 422
    invalid_currency = client.get("/api/forecasts/cash-flow?currency=USD")
    assert invalid_currency.status_code == 422
