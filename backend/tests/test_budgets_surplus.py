from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import RecurringBill, SavingsContribution, SavingsGoal, SurplusSuggestion
from app.services.budgeting import month_bounds
from app.services.surplus import CONTRIBUTION_NOTE
from tests.test_planning import register
from tests.test_twin import HEADERS, TODAY, seed_history, setup_user


def _items(body: dict) -> dict[str, dict]:
    return {item["category_name"]: item for item in body["items"]}


def _add_goal(user_id, name: str, target: str, months_ahead: int | None) -> None:
    with SessionLocal() as db:
        target_date = TODAY + timedelta(days=31 * months_ahead) if months_ahead else None
        db.add(SavingsGoal(user_id=user_id, name=name, target_amount=Decimal(target), currency="INR", target_date=target_date))
        db.commit()


def test_new_user_gets_a_message_instead_of_limits(client: TestClient) -> None:
    setup_user(client, "budget-new@example.com")
    body = client.get("/api/budgets/suggestions").json()
    assert body["available"] is False
    assert "28 days" in body["message"]
    assert body["items"] == []


def test_limits_follow_income_bills_and_goal_saving(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "budget-dynamic@example.com")
    seed_history(user_id, account_id, days=130, salary=50000, rent=15000, daily_spend=900)

    relaxed = client.get("/api/budgets/suggestions").json()
    assert relaxed["available"] is True
    assert relaxed["basis"] == "your last 3 full months"
    assert Decimal(relaxed["expected_income"]) == Decimal("50000.00")
    assert any(item["kind"] == "regular_payment" for item in relaxed["committed"])  # rent was detected
    items = _items(relaxed)
    assert set(items) == {"Groceries", "Food & Dining"}
    for item in items.values():
        # Spending fits, so each limit is the typical month rounded up to 10 units.
        assert Decimal(item["typical"]) <= Decimal(item["suggested"]) < Decimal(item["typical"]) + 10
        assert item["reasons"][0].startswith("A typical month for you is INR")
    assert "fits in" in relaxed["summary"]

    # A goal needing 20,000 a month plus a yearly bill due this month squeeze the room.
    _add_goal(user_id, "Emergency fund", "60000.00", months_ahead=3)
    month_start, month_end = month_bounds(TODAY)
    with SessionLocal() as db:
        db.add(RecurringBill(user_id=user_id, name="Car insurance", amount=Decimal("6000.00"), currency="INR", frequency="yearly", due_date=max(TODAY, month_end - timedelta(days=1))))
        db.commit()
    tight = client.get("/api/budgets/suggestions").json()
    committed = {item["name"]: item for item in tight["committed"]}
    assert "Car insurance" in committed and "Emergency fund (goal saving)" in committed
    assert Decimal(tight["room"]) < Decimal(relaxed["room"]) - Decimal("20000")
    items = _items(tight)
    food, groceries = items["Food & Dining"], items["Groceries"]
    assert food["kind"] == "flexible" and groceries["kind"] == "essential"
    # Flexible spending is cut first; essentials by at most 10% (before rounding up).
    assert Decimal(food["suggested"]) < Decimal(food["typical"]) * Decimal("0.8")
    assert Decimal(groceries["suggested"]) >= Decimal(groceries["typical"]) * Decimal("0.9")
    assert any(reason.startswith("Lowered about") for reason in food["reasons"])
    assert "flexible categories are lowered first" in tight["summary"] or "short" in tight["summary"]


def test_apply_keeps_manual_limits_unless_chosen(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "budget-apply@example.com")
    seed_history(user_id, account_id, days=100)
    suggestions = _items(client.get("/api/budgets/suggestions").json())
    groceries_id = suggestions["Groceries"]["category_id"]
    manual = client.post("/api/budgets", json={"category_id": groceries_id, "amount": "1234.00", "currency": "INR"}, headers=HEADERS)
    assert manual.status_code == 201 and manual.json()["limit_source"] == "manual"

    after = _items(client.get("/api/budgets/suggestions").json())
    assert after["Groceries"]["manual_override"] is True
    assert Decimal(after["Groceries"]["change"]) == Decimal(after["Groceries"]["suggested"]) - Decimal("1234.00")

    applied = client.post("/api/budgets/suggestions/apply", json={"currency": "INR"}, headers=HEADERS).json()
    assert applied["skipped_manual"] == ["Groceries"]
    assert [b["category_name"] for b in applied["applied"]] == ["Food & Dining"]
    food = applied["applied"][0]
    assert food["limit_source"] == "suggested" and food["limit_reason"].startswith("A typical month")
    budgets = {b["category_name"]: b for b in client.get("/api/budgets").json()}
    assert budgets["Groceries"]["amount"] == "1234.00"

    # Choosing the category explicitly replaces the manual limit.
    chosen = client.post("/api/budgets/suggestions/apply", json={"currency": "INR", "category_ids": [groceries_id]}, headers=HEADERS).json()
    assert chosen["applied"][0]["limit_source"] == "suggested"
    assert chosen["applied"][0]["amount"] == after["Groceries"]["suggested"]
    # Editing by hand makes it a manual override again.
    edited = client.patch(f"/api/budgets/{chosen['applied'][0]['id']}", json={"amount": "999.00"}, headers=HEADERS).json()
    assert edited["limit_source"] == "manual" and edited["limit_reason"] is None

    bad = client.post("/api/budgets/suggestions/apply", json={"currency": "INR", "category_ids": [account_id.hex]}, headers=HEADERS)
    assert bad.status_code == 422


def test_surplus_is_split_across_goals_and_recorded(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "surplus@example.com", opening="150000.00")
    seed_history(user_id, account_id, days=120)
    _add_goal(user_id, "Laptop", "30000.00", months_ahead=3)
    _add_goal(user_id, "Holiday", "200000.00", months_ahead=None)

    first = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert first["status"] == "suggested" and first["id"]
    surplus = Decimal(first["surplus_amount"])
    assert surplus > 0 and surplus % 10 == 0
    assert "Twin" in first["explanation"]
    labels = [line["label"] for line in first["lines"]]
    assert labels[0] == "Balance today" and "Left after bills, budgets and buffer" in labels
    buffer = next(line for line in first["lines"] if line["label"].startswith("Safety buffer"))
    assert Decimal(buffer["amount"]) < 0  # one ordinary month stays in the account
    items = {item["goal_name"]: item for item in first["items"]}
    assert items["Laptop"]["reason"].startswith("Covers this month's INR 10,000")
    assert sum(Decimal(item["suggested_amount"]) for item in first["items"]) <= surplus

    # Asking again with nothing changed reuses the same record.
    again = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert again["id"] == first["id"]

    laptop, holiday = items["Laptop"], items["Holiday"]
    accepted = client.post(
        f"/api/surplus/suggestions/{first['id']}/accept",
        json={"items": [{"item_id": laptop["id"], "amount": "5000.00"}, {"item_id": holiday["id"], "amount": "0"}]},
        headers=HEADERS,
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["status"] == "accepted" and body["decided_at"]
    assert {i["goal_name"]: i["accepted_amount"] for i in body["items"]} == {"Laptop": "5000.00", "Holiday": "0.00"}
    with SessionLocal() as db:
        contributions = list(db.scalars(select(SavingsContribution).where(SavingsContribution.user_id == user_id)))
    assert [(c.amount, c.note) for c in contributions] == [(Decimal("5000.00"), CONTRIBUTION_NOTE)]

    assert client.post(f"/api/surplus/suggestions/{first['id']}/accept", headers=HEADERS).status_code == 409
    assert client.post(f"/api/surplus/suggestions/{first['id']}/dismiss", headers=HEADERS).status_code == 409
    history = client.get("/api/surplus/suggestions").json()
    assert [h["status"] for h in history] == ["accepted"]

    # Another user cannot see or accept it.
    register(client, "surplus-other@example.com")
    assert client.post(f"/api/surplus/suggestions/{first['id']}/accept", headers=HEADERS).status_code == 404
    assert client.get("/api/surplus/suggestions").json() == []


def test_raising_an_amount_is_refused_and_old_suggestions_expire(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "surplus-expire@example.com", opening="150000.00")
    seed_history(user_id, account_id, days=120)
    _add_goal(user_id, "Laptop", "30000.00", months_ahead=3)
    first = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    item = first["items"][0]
    too_much = Decimal(item["suggested_amount"]) + 1
    refused = client.post(f"/api/surplus/suggestions/{first['id']}/accept", json={"items": [{"item_id": item["id"], "amount": str(too_much)}]}, headers=HEADERS)
    assert refused.status_code == 409

    with SessionLocal() as db:
        goal = db.scalar(select(SavingsGoal).where(SavingsGoal.user_id == user_id))
        db.add(SavingsContribution(user_id=user_id, goal_id=goal.id, amount=Decimal("2000.00"), contributed_at=datetime.now(timezone.utc)))
        db.commit()
    second = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert second["id"] != first["id"]
    with SessionLocal() as db:
        old = db.get(SurplusSuggestion, __import__("uuid").UUID(first["id"]))
        assert old.status == "expired" and old.decided_at is not None
    dismissed = client.post(f"/api/surplus/suggestions/{second['id']}/dismiss", headers=HEADERS).json()
    assert dismissed["status"] == "dismissed"


def test_no_surplus_when_money_is_tight(client: TestClient) -> None:
    user_id, account_id = setup_user(client, "surplus-tight@example.com", opening="0.00")
    seed_history(user_id, account_id, days=100, salary=30000, rent=20000, daily_spend=600)
    _add_goal(user_id, "Laptop", "30000.00", months_ahead=3)
    body = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert body["status"] == "none" and body["id"] is None
    assert Decimal(body["surplus_amount"]) == 0
    # The Twin already sees a shortfall, so the same rule that raises the alert holds the surplus back.
    assert body["explanation"].startswith("Hold off for now")
    assert "simulated futures" in body["explanation"]
    with SessionLocal() as db:
        assert db.scalar(select(SurplusSuggestion.id)) is None


def test_occasional_categories_use_the_average_month(client: TestClient) -> None:
    from app.models import Transaction
    from app.services.categorization import ensure_default_categories

    user_id, account_id = setup_user(client, "budget-sparse@example.com")
    seed_history(user_id, account_id, days=130)
    month_start, _ = month_bounds(TODAY)
    one_month_ago = month_start - timedelta(days=10)  # inside last full month only
    with SessionLocal() as db:
        categories = {c.name: c.id for c in ensure_default_categories(db, user_id=user_id)}
        db.add(Transaction(user_id=user_id, financial_account_id=account_id, category_id=categories["Healthcare"], amount=Decimal("3000.00"), currency="INR", direction="expense", description="Clinic", categorization_source="dictionary", occurred_at=datetime.combine(one_month_ago, datetime.min.time(), timezone.utc)))
        db.commit()
    healthcare = _items(client.get("/api/budgets/suggestions").json())["Healthcare"]
    assert Decimal(healthcare["typical"]) == Decimal("1000.00")  # 3,000 over 3 months
    assert "average, as you spend here only in some months" in healthcare["reasons"][0]
