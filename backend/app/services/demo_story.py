"""The freelancer demo: generated data that tells a 5-minute story.

A freelance designer with irregular client payments, a yearly health-insurance premium
due in about three weeks, food-delivery orders that add up, a streaming plan that just
went up in price, and a few unclear UPI payments for the Review queue. Every transaction
is generated (source "demo_seed") and labelled as demo data in the app. Transactions go
through the real categorizer, so the Review queue and AI Accuracy pages show real behaviour
on generated narrations.

The script in docs/DEMO_SCRIPT.md walks through it. Its last step adds the client payment
that "just arrived" (DEMO_INVOICE) so the Twin and the surplus suggestion visibly react.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import (
    Budget,
    FinancialAccount,
    RecurringBill,
    SavingsContribution,
    SavingsGoal,
    Transaction,
)
from app.services.budgeting import month_bounds
from app.services.categorization import Categorizer, ensure_default_categories, get_or_create_category
from app.services.categorization.pipeline import apply_prediction
from app.services.finance import transaction_fingerprint

SOURCE = "demo_seed"
HISTORY_DAYS = 180
OPENING_BALANCE = Decimal("5000.00")
INSURANCE_PREMIUM = Decimal("52000.00")
EMERGENCY_FUND_TRANSFERS = (150, 90, 40)
LAPTOP_TRANSFERS = (120, 60)
GOAL_TRANSFERS = [(d, 15000) for d in EMERGENCY_FUND_TRANSFERS] + [(d, 10000) for d in LAPTOP_TRANSFERS]
# What the presenter adds in the last step of the demo script.
DEMO_INVOICE = {"description": "NEFT CR NORTHWIND LABS INV-2107", "amount": Decimal("120000.00")}


@dataclass
class Row:
    days_ago: int
    description: str
    amount: Decimal
    direction: str = "expense"
    hour: int = 13
    merchant: str | None = None


def _money(value: float) -> Decimal:
    return Decimal(str(round(value))).quantize(Decimal("0.01"))


def _rows(today: date) -> list[Row]:
    rng = random.Random(2107)
    rows: list[Row] = []

    def monthly(
        day_of_month: int, description: str, amount: float, jitter: float = 0.0, merchant: str | None = None
    ) -> None:
        for back in range(7):
            index = today.year * 12 + today.month - 1 - back
            day = date(index // 12, index % 12 + 1, min(day_of_month, 28))
            days_ago = (today - day).days
            if 0 < days_ago <= HISTORY_DAYS:
                rows.append(Row(days_ago, description, _money(amount * (1 + rng.uniform(-jitter, jitter))), hour=10, merchant=merchant))

    # Irregular client payments: lumpy, and the most recent client is paying late.
    for days_ago, client, amount in (
        (176, "NEFT CR BRIGHTPATH MEDIA INV-1983", 69000),
        (158, "IMPS CR KESTREL APPS PVT LTD", 33000),
        (141, "NEFT CR NORTHWIND LABS INV-2012", 77000),
        (119, "UPI CR ORBIT STUDIO/projectpay", 26000),
        (104, "NEFT CR BRIGHTPATH MEDIA INV-2040", 63000),
        (83, "IMPS CR KESTREL APPS PVT LTD", 39000),
        (66, "NEFT CR NORTHWIND LABS INV-2066", 74000),
        (47, "UPI CR ORBIT STUDIO/projectpay", 31000),
        (33, "NEFT CR BRIGHTPATH MEDIA INV-2091", 52000),
    ):
        rows.append(Row(days_ago, client, Decimal(amount), "income", hour=11))

    monthly(5, "UPI/RAJESH KUMAR/rajeshk@okaxis/House rent", 21000)
    monthly(2, "NEFT/WEWORK INDIA PVT LTD/Monthly desk", 7500, merchant="WeWork")
    monthly(9, "BBPS/BESCOM/Electricity bill", 1800, jitter=0.2, merchant="BESCOM")
    monthly(12, "ACT FIBERNET BROADBAND AUTOPAY", 1179, merchant="ACT Fibernet")
    monthly(16, "SPOTIFY INDIA SUBSCRIPTION", 119, merchant="Spotify")
    # Netflix went from 499 to 649 on the latest charge.
    for back, amount in ((5, 499), (4, 499), (3, 499), (2, 499), (1, 499), (0, 649)):
        index = today.year * 12 + today.month - 1 - back
        day = date(index // 12, index % 12 + 1, 8)
        days_ago = (today - day).days
        if days_ago <= 0:
            day = date(index // 12, index % 12 + 1, 1)
            days_ago = (today - day).days
        if 0 < days_ago <= HISTORY_DAYS:
            rows.append(Row(days_ago, "NETFLIX.COM SUBSCRIPTION", Decimal(amount), hour=7, merchant="Netflix"))

    for days_ago in range(1, HISTORY_DAYS + 1):
        # Food delivery: frequent and small, busier lately.
        if rng.random() < (0.42 if days_ago <= 30 else 0.25):
            app = "Swiggy" if rng.random() < 0.7 else "Zomato"
            rows.append(Row(days_ago, f"UPI/{app.upper()}/{app.lower()}@icici/Order {rng.randint(1000, 9999)}",
                            _money(rng.uniform(220, 480)), hour=21, merchant=app))
        if days_ago % 7 == 3:
            rows.append(Row(days_ago, "UPI/BIGBASKET/bigbasket@hdfcbank/Groceries", _money(rng.uniform(1100, 2200)), hour=18, merchant="BigBasket"))
        if rng.random() < 0.12:
            rows.append(Row(days_ago, "UPI/SRI LAKSHMI KIRANA STORES/kirana@ybl", _money(rng.uniform(120, 520)), hour=19))
        if rng.random() < 0.2:
            rows.append(Row(days_ago, "UPI/UBER INDIA/uber@axisbank/Trip", _money(rng.uniform(140, 460)), hour=9, merchant="Uber"))
        if rng.random() < 0.035:
            rows.append(Row(days_ago, "AMAZON PAY INDIA ORDER", _money(rng.uniform(700, 3800)), hour=15, merchant="Amazon"))
        if rng.random() < 0.025:
            rows.append(Row(days_ago, "APOLLO PHARMACY", _money(rng.uniform(250, 1400)), hour=17, merchant="Apollo Pharmacy"))

    # Money moved to a savings account for the goals (matches the goal contributions below).
    for days_ago, amount in GOAL_TRANSFERS:
        rows.append(Row(days_ago, "IMPS/SELF TRANSFER/to own savings a/c XX4821", Decimal(amount), hour=12))

    # Unclear payments that land in the Review queue.
    rows += [
        Row(26, "UPI/9845012345@ybl/Payment", Decimal("1500.00"), hour=20),
        Row(19, "POS 4410 VKR ENTERPRISES", Decimal("2340.00"), hour=16),
        Row(14, "UPI/ANITA SHARMA/anita.s@oksbi/dinner split", Decimal("850.00"), hour=22),
        Row(11, "IMPS/P2A/882311/transfer", Decimal("5000.00"), hour=12),
        Row(6, "UPI/PRIYA NAIR/priya.n@okhdfcbank/Gift", Decimal("1200.00"), hour=19),
        Row(3, "POS 7781 SHREE GANESH TRADERS", Decimal("1680.00"), hour=17),
    ]
    return rows


def load_freelancer_story(db: Session, *, user_id: UUID, today: date | None = None) -> dict[str, int]:
    today = today or datetime.now(timezone.utc).date()
    ensure_default_categories(db, user_id=user_id)
    account = FinancialAccount(
        user_id=user_id,
        display_name="Freelance Current",
        institution_name="Demo Bank (generated data)",
        account_type="current",
        currency="INR",
        opening_balance=OPENING_BALANCE,
    )
    db.add(account)
    db.flush()

    categorizer = Categorizer(db, user_id=user_id, use_llm=False)
    rows = _rows(today)
    for row in rows:
        occurred = datetime.combine(today - timedelta(days=row.days_ago), time(row.hour), timezone.utc)
        prediction = categorizer.predict(row.merchant, row.description, row.direction)
        category = get_or_create_category(db, user_id=user_id, name=prediction.name, direction=row.direction)
        transaction = Transaction(
            user_id=user_id,
            financial_account_id=account.id,
            category_id=category.id,
            amount=row.amount,
            currency="INR",
            direction=row.direction,
            description=row.description,
            merchant=row.merchant,
            notes=None,
            source=SOURCE,
            is_recurring=False,
            fingerprint=transaction_fingerprint(
                account_id=account.id,
                occurred_at=occurred,
                amount=row.amount,
                direction=row.direction,
                description=row.description,
                merchant=row.merchant,
            ),
            occurred_at=occurred,
        )
        apply_prediction(transaction, prediction)
        db.add(transaction)

    categories = {category.name: category for category in ensure_default_categories(db, user_id=user_id)}

    def next_day(day_of_month: int) -> date:
        candidate = today.replace(day=min(day_of_month, 28))
        if candidate <= today:
            candidate = month_bounds(today)[1].replace(day=min(day_of_month, 28))
        return candidate

    bills = [
        RecurringBill(user_id=user_id, category_id=categories["Healthcare"].id, name="Family health insurance premium",
                      amount=INSURANCE_PREMIUM, currency="INR", frequency="yearly", due_date=today + timedelta(days=20)),
        RecurringBill(user_id=user_id, category_id=categories["Utilities"].id, name="ACT Fibernet broadband",
                      amount=Decimal("1179.00"), currency="INR", frequency="monthly", due_date=next_day(12)),
        RecurringBill(user_id=user_id, category_id=categories["Subscriptions"].id, name="Netflix",
                      amount=Decimal("649.00"), currency="INR", frequency="monthly", due_date=next_day(8)),
        RecurringBill(user_id=user_id, category_id=categories["Housing"].id, name="WeWork desk",
                      amount=Decimal("7500.00"), currency="INR", frequency="monthly", due_date=next_day(2)),
    ]
    db.add_all(bills)

    goals = [
        (SavingsGoal(user_id=user_id, name="Emergency fund", target_amount=Decimal("200000.00"),
                     currency="INR", target_date=today + timedelta(days=548)), EMERGENCY_FUND_TRANSFERS, Decimal("15000.00")),
        (SavingsGoal(user_id=user_id, name="New laptop", target_amount=Decimal("85000.00"),
                     currency="INR", target_date=today + timedelta(days=240)), LAPTOP_TRANSFERS, Decimal("10000.00")),
    ]
    for goal, days, amount in goals:
        db.add(goal)
        db.flush()
        for days_ago in days:
            db.add(SavingsContribution(user_id=user_id, goal_id=goal.id, amount=amount,
                                       note="Demo contribution (generated): moved to savings a/c",
                                       contributed_at=datetime.combine(today - timedelta(days=days_ago), time(12), timezone.utc)))

    month_start, month_end = month_bounds(today)
    limits = (("Food & Dining", "3500.00"), ("Groceries", "8000.00"), ("Transportation", "2500.00"))
    for name, amount in limits:
        db.add(Budget(user_id=user_id, category_id=categories[name].id, name=name, amount=Decimal(amount),
                      currency="INR", period_start=month_start, period_end=month_end, limit_source="manual"))
    db.flush()
    return {
        "account_count": 1,
        "transaction_count": len(rows),
        "budget_count": len(limits),
        "bill_count": len(bills),
        "goal_count": len(goals),
    }
