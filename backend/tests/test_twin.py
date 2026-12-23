from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import RecurringBill, SavingsContribution, SavingsGoal, Transaction, User
from app.services.categorization import ensure_default_categories
from app.services.twin import build_twin
from app.services.twin.backtest import _prophet_status, run_backtest
from app.services.twin.history import add_months
from tests.test_planning import FRONTEND_ORIGIN, register

HEADERS = {"Origin": FRONTEND_ORIGIN}
TODAY = datetime.now(timezone.utc).date()


def setup_user(client: TestClient, email: str, opening: str = "20000.00") -> tuple[UUID, UUID]:
    register(client, email)
    account = client.post(
        "/api/accounts",
        json={
            "display_name": "Main",
            "institution_name": "Bank",
            "account_type": "savings",
            "opening_balance": opening,
            "currency": "INR",
        },
        headers=HEADERS,
    ).json()
    with SessionLocal() as db:
        user_id = db.scalar(select(User.id).where(User.email == email))
    return user_id, UUID(account["id"])


def seed_history(
    user_id: UUID,
    account_id: UUID,
    *,
    days: int,
    salary: int | None = 50000,
    daily_spend: int = 900,
    rent: int | None = 15000,
    freelance: int | None = None,
    seed: int = 3,
) -> None:
    """Write a realistic history directly: salary on the 1st, rent on the 5th, daily spending."""
    rng = np.random.default_rng(seed)
    with SessionLocal() as db:
        categories = {c.name: c.id for c in ensure_default_categories(db, user_id=user_id)}
        rows = []

        def add(day: date, amount: float, direction: str, description: str, category: str, merchant=None):
            rows.append(
                Transaction(
                    user_id=user_id,
                    financial_account_id=account_id,
                    category_id=categories[category],
                    amount=Decimal(str(round(amount, 2))),
                    currency="INR",
                    direction=direction,
                    description=description,
                    merchant=merchant,
                    categorization_source="dictionary",
                    occurred_at=datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(hours=12),
                )
            )

        for offset in range(days, -1, -1):
            day = TODAY - timedelta(days=offset)
            if salary and day.day == 1:
                add(day, salary, "income", "NEFT SALARY ACME TECH", "Salary", "Acme Tech")
            if rent and day.day == 5:
                add(day, rent, "expense", "House rent", "Housing", "Landlord")
            if freelance and rng.random() < 0.06:
                add(day, freelance * rng.uniform(0.3, 1.7), "income", "Client payment", "Freelance Income")
            spend = rng.gamma(2.0, daily_spend / 2.0)
            add(day, spend, "expense", "Groceries and food", "Groceries" if rng.random() < 0.5 else "Food & Dining")
        db.add_all(rows)
        db.commit()


def test_new_user_gets_clear_messages_instead_of_numbers(client: TestClient) -> None:
    setup_user(client, "twin-new@example.com")
    simulation = client.get("/api/twin/simulation").json()
    assert simulation["data"]["quality"] == "none"
    assert simulation["daily"] == [] and simulation["monthly"] == []
    assert simulation["shortfall_probability"] is None
    assert "3 weeks" in simulation["summary"]

    answer = client.post("/api/twin/afford", json={"item_name": "Phone", "amount": "20000"}, headers=HEADERS).json()
    assert answer["verdict"] == "unknown"
    safe = client.get("/api/twin/safe-to-spend").json()
    assert safe["amount"] is None
    backtest = client.get("/api/twin/backtest").json()
    assert backtest["enough_data"] is False and backtest["windows"] == 0
    assert "No accuracy can be claimed" in backtest["message"]


def test_simulation_is_deterministic_and_well_formed(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-salary@example.com")
    seed_history(user_id, account_id, days=200)
    with SessionLocal() as db:
        db.add(RecurringBill(user_id=user_id, name="House rent", amount=Decimal("15000.00"), currency="INR", frequency="monthly", due_date=add_months(TODAY, 0, 5) if TODAY.day < 5 else add_months(TODAY, 1, 5)))
        db.commit()
        history, first, _ = build_twin(db, user_id=user_id, seed=42)
        _, second, _ = build_twin(db, user_id=user_id, seed=42)
    assert first is not None and second is not None
    assert np.array_equal(first.balances, second.balances)  # seeded
    assert first.balances.dtype == np.int64  # integer minor units, never float money
    assert first.paths == 1000
    assert history.quality == "adequate"
    assert [stream.day_of_month for stream in history.streams] == [1]
    assert history.matched_bill_payments >= 6  # past rent payments are not double counted

    body = client.get("/api/twin/simulation").json()
    assert body["data"]["quality"] == "adequate"
    assert 360 <= len(body["daily"]) <= 366
    assert len(body["monthly"]) == 12
    for point in body["daily"][::30]:
        assert Decimal(point["low"]) <= Decimal(point["median"]) <= Decimal(point["high"])
    for month in body["monthly"]:
        assert 0 <= month["shortfall_probability"] <= 1
    for month in body["monthly"][1:]:  # the first is the rest of this month, after the 5th
        assert Decimal(month["fixed_outflows"]) >= Decimal("15000.00")
    assert body["assumptions"]["paths"] == 1000
    assert body["assumptions"]["regular_income"][0]["day_of_month"] == 1
    assert body["shortfall_probability"] < 0.05  # income comfortably above spending
    assert "very likely to stay above zero" in body["summary"]
    assert client.get("/api/twin/simulation").json()["daily"] == body["daily"]  # stable on refresh


def test_deficit_shows_risk_date_and_drivers(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-deficit@example.com", opening="10000.00")
    seed_history(user_id, account_id, days=150, salary=30000, daily_spend=1300, rent=None)
    body = client.get("/api/twin/simulation").json()
    assert body["shortfall_probability"] > 0.5
    assert body["earliest_risk_date"] is not None
    assert body["drivers"][0]["kind"] == "deficit"
    risks = [month["shortfall_probability"] for month in body["monthly"]]
    assert max(risks) > 0.9
    assert Decimal(body["monthly"][-1]["end_balance"]["median"]) < Decimal(body["monthly"][0]["end_balance"]["median"])


def test_thin_history_is_simulated_with_a_warning(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-thin@example.com")
    seed_history(user_id, account_id, days=35)
    body = client.get("/api/twin/simulation").json()
    assert body["data"]["quality"] == "thin"
    assert "deliberately wide" in body["data"]["message"]
    assert any("wide random overall level" in note for note in body["assumptions"]["notes"])
    assert body["monthly"]

    short_user, short_account = setup_user(client, "twin-tiny@example.com")
    seed_history(short_user, short_account, days=10)
    tiny = client.get("/api/twin/simulation").json()  # signed in as the newest user
    assert tiny["data"]["quality"] == "too_little"
    assert tiny["daily"] == []


def test_can_i_afford_this_verdicts_installments_and_goals(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-afford@example.com")
    seed_history(user_id, account_id, days=200)
    with SessionLocal() as db:
        goal = SavingsGoal(user_id=user_id, name="Trip", target_amount=Decimal("60000.00"), currency="INR", target_date=add_months(TODAY, 12))
        db.add(goal)
        db.flush()
        db.add(SavingsContribution(user_id=user_id, goal_id=goal.id, amount=Decimal("6000.00")))
        db.commit()

    small = client.post("/api/twin/afford", json={"item_name": "Headphones", "amount": "2000"}, headers=HEADERS)
    assert small.status_code == 200, small.text
    small = small.json()
    assert small["verdict"] == "yes"
    assert small["earliest_safe_date"] == TODAY.isoformat()
    assert small["shortfall_probability"] <= 0.05
    assert [option["months"] for option in small["installments"]] == [3, 6, 12]
    assert small["goal_effects"][0]["name"] == "Trip"
    assert small["goal_effects"][0]["delay_months"] == 1
    assert "move back about 1 month" in small["goal_note"]
    assert len(small["before_after"]) >= 12
    first = small["before_after"][1]
    assert Decimal(first["without"]) - Decimal(first["with_purchase"]) == Decimal("2000.00")

    huge = client.post("/api/twin/afford", json={"item_name": "Car", "amount": "900000"}, headers=HEADERS).json()
    assert huge["verdict"] in ("wait", "no")
    assert huge["shortfall_probability"] > 0.05
    assert huge["goal_effects"][0]["delay_months"] > small["goal_effects"][0]["delay_months"]
    assert any("chance" in line for line in huge["explanation"])
    twelve = next(option for option in huge["installments"] if option["months"] == 12)
    assert Decimal(twelve["monthly_amount"]) == Decimal("75000.00")

    # A purchase a little larger than today's spare money: waiting for salary helps.
    medium = client.post("/api/twin/afford", json={"item_name": "Laptop", "amount": "60000"}, headers=HEADERS).json()
    if medium["verdict"] == "wait":
        assert medium["earliest_safe_date"] > TODAY.isoformat()

    past = client.post("/api/twin/afford", json={"item_name": "X", "amount": "10", "date": (TODAY - timedelta(days=1)).isoformat()}, headers=HEADERS)
    assert past.status_code == 422
    far = client.post("/api/twin/afford", json={"item_name": "X", "amount": "10", "date": (TODAY + timedelta(days=400)).isoformat()}, headers=HEADERS)
    assert far.status_code == 422
    assert client.get("/api/twin/simulation?currency=USD").status_code == 422


def test_safe_to_spend_uses_next_income_date(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-safe@example.com")
    seed_history(user_id, account_id, days=200)
    body = client.get("/api/twin/safe-to-spend").json()
    expected_payday = add_months(TODAY, 1, 1)
    assert body["next_income_date"] == expected_payday.isoformat()
    assert body["next_income_source"] == "Acme Tech"
    assert Decimal(body["amount"]) > 0
    assert Decimal(body["amount"]) % 1 == 0
    assert body["risk_limit"] == 0.05
    assert "on top of your usual spending" in body["explanation"]

    # Other users never see this data.
    client.post("/api/auth/logout", headers=HEADERS)
    setup_user(client, "twin-safe-other@example.com")
    assert client.get("/api/twin/safe-to-spend").json()["amount"] is None


def test_irregular_income_without_salary_falls_back_to_30_days(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-freelance@example.com", opening="80000.00")
    seed_history(user_id, account_id, days=200, salary=None, freelance=25000)
    safe = client.get("/api/twin/safe-to-spend").json()
    assert safe["next_income_date"] is None
    assert safe["window_days"] == 30
    assert "no regular income was found" in safe["explanation"]
    body = client.get("/api/twin/simulation").json()
    assert any(driver["kind"] == "irregular_income" for driver in body["drivers"])


def test_backtest_compares_methods_honestly(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-backtest@example.com")
    seed_history(user_id, account_id, days=200)
    body = client.get("/api/twin/backtest").json()
    assert body["enough_data"] is True
    assert body["windows"] >= 3
    methods = {method["key"]: method for method in body["methods"]}
    for key in ("baseline", "seasonal"):
        assert methods[key]["available"] is True
        assert Decimal(methods[key]["net_30d_mae"]) >= 0
        assert Decimal(methods[key]["balance_path_mae"]) >= 0
        assert methods[key]["windows"] == body["windows"]
    available, _ = _prophet_status()
    assert methods["prophet"]["available"] is available
    if not available:
        assert methods["prophet"]["net_30d_mae"] is None
        assert "not installed" in methods["prophet"]["unavailable_reason"]
    if body["best_method"] is not None:
        assert body["best_method"] in methods

    with SessionLocal() as db:
        cached = run_backtest(db, user_id=user_id, currency="INR")
    assert cached.model_dump(mode="json") == body


def test_backtest_flags_short_history(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "twin-backtest-short@example.com")
    seed_history(user_id, account_id, days=100)
    body = client.get("/api/twin/backtest").json()
    assert body["enough_data"] is False
    assert 1 <= body["windows"] < 3
    assert body["best_method"] is None
    assert "compared fairly" in body["message"]


def test_demo_data_is_labelled_as_generated(client: TestClient) -> None:
    register(client, "twin-demo@example.com")
    assert client.post("/api/demo-data", headers=HEADERS).status_code == 201
    simulation = client.get("/api/twin/simulation").json()
    assert simulation["data"]["is_mostly_demo_data"] is True
    assert "generated, not real transactions" in simulation["data"]["message"]
    backtest = client.get("/api/twin/backtest").json()
    assert "say nothing about real-world accuracy" in backtest["message"]
