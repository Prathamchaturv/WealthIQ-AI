import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.expressions import money_sum
from app.models import Notification, RecurringBill, SavingsContribution, SavingsGoal, User
from app.services.alerts import get_preferences, send_push, wants
from app.services.insights import generate_financial_insights
from app.services.twin import build_twin
from app.services.twin.history import available_currencies
from app.services.twin.report import percent_text
from app.services.twin.simulation import ALERT_HORIZON_DAYS as SHORTFALL_ALERT_DAYS, earliest_risk_day

logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")


def _insert_notification(
    db: Session,
    *,
    user_id: UUID,
    event_key: str,
    title: str,
    message: str,
    notification_type: str,
    created_at: datetime,
    created: list[Notification],
) -> bool:
    if db.scalar(
        select(Notification.id).where(
            Notification.user_id == user_id,
            Notification.event_key == event_key,
        )
    ):
        return False
    notification = Notification(
        user_id=user_id,
        event_key=event_key,
        title=title[:120],
        message=message,
        notification_type=notification_type,
        created_at=created_at,
    )
    try:
        with db.begin_nested():
            db.add(notification)
            db.flush()
    except IntegrityError:
        return False
    created.append(notification)
    return True


def _shortfall_alerts(db: Session, *, user_id: UUID, today: date) -> list[dict]:
    """A warning when the Twin gives a 10%+ chance of going below zero within 60 days."""
    alerts = []
    for currency in available_currencies(db, user_id=user_id):
        _, simulation, _ = build_twin(db, user_id=user_id, currency=currency, today=today)  # same futures as the Twin page
        if simulation is None:
            continue
        index = earliest_risk_day(simulation)
        if index is None or index >= SHORTFALL_ALERT_DAYS:
            continue
        risk_day = simulation.start + timedelta(days=index)
        by_then = float((simulation.balances[:, : index + 1].min(axis=1) < 0).mean())
        alerts.append(
            {
                # One alert per currency and month at risk, however often the cycle runs.
                "event_key": f"twin-shortfall:{currency}:{risk_day:%Y-%m}",
                "title": f"Possible {currency} shortfall around {risk_day:%d %b}",
                "message": (
                    f"In {percent_text(by_then)} of 1,000 simulated futures your {currency} balance "
                    f"goes below zero by {risk_day:%d %b %Y}. Open WealthIQ Twin to see what drives it."
                ),
            }
        )
    return alerts


def run_reminder_cycle(
    db: Session,
    *,
    today: date | None = None,
    user_id: UUID | None = None,
) -> int:
    cycle_date = today or datetime.now(timezone.utc).date()
    created_at = datetime.now(timezone.utc)
    created_count = 0
    pending_push: dict[UUID, list[Notification]] = {}

    user_query = select(User.id)
    if user_id is not None:
        user_query = user_query.where(User.id == user_id)
    for current_user_id in list(db.scalars(user_query)):
        preference = get_preferences(db, user_id=current_user_id)
        created: list[Notification] = []

        def insert(*, event_key: str, **fields) -> int:
            if not wants(preference, event_key):
                return 0
            return int(
                _insert_notification(
                    db,
                    user_id=current_user_id,
                    event_key=event_key,
                    created_at=created_at,
                    created=created,
                    **fields,
                )
            )

        if preference.shortfall_warnings:
            for alert in _shortfall_alerts(db, user_id=current_user_id, today=cycle_date):
                created_count += insert(notification_type="warning", **alert)

        for insight in generate_financial_insights(
            db, user_id=current_user_id, today=cycle_date
        ):
            if insight.insight_type == "bill_risk":
                continue
            created_count += insert(
                event_key=f"insight:{insight.id}",
                title=insight.title,
                message=insight.description,
                notification_type=(
                    "warning" if insight.severity in {"medium", "high"} else "info"
                ),
            )

        due_bills = db.scalars(
            select(RecurringBill).where(
                RecurringBill.user_id == current_user_id,
                RecurringBill.is_active.is_(True),
                RecurringBill.due_date <= cycle_date + timedelta(days=3),
            )
        )
        for bill in due_bills:
            if bill.due_date < cycle_date:
                event_key = f"bill-overdue:{bill.id}:{bill.due_date.isoformat()}"
                title = f"{bill.name} is overdue"
                message = (
                    f"{bill.currency} {bill.amount:.2f} was due on "
                    f"{bill.due_date:%b %d, %Y}. Review the bill and update its due date after payment."
                )
                notification_type = "warning"
            else:
                event_key = f"bill-reminder:{bill.id}:{bill.due_date.isoformat()}"
                days_until_due = (bill.due_date - cycle_date).days
                title = f"{bill.name} is due soon"
                message = (
                    f"{bill.currency} {bill.amount:.2f} is due "
                    f"{'today' if days_until_due == 0 else f'in {days_until_due} day(s)' }."
                )
                notification_type = "info"
            created_count += insert(
                event_key=event_key,
                title=title,
                message=message,
                notification_type=notification_type,
            )

        goals = db.scalars(
            select(SavingsGoal).where(SavingsGoal.user_id == current_user_id)
        )
        for goal in goals:
            saved = Decimal(
                db.scalar(
                    select(money_sum(SavingsContribution.amount)).where(
                        SavingsContribution.user_id == current_user_id,
                        SavingsContribution.goal_id == goal.id,
                    )
                )
                or ZERO
            )
            if goal.target_amount <= ZERO:
                continue
            progress = saved / goal.target_amount
            for milestone in (Decimal("0.25"), Decimal("0.50"), Decimal("0.75"), Decimal("1.00")):
                if progress < milestone:
                    continue
                percentage = int(milestone * 100)
                created_count += insert(
                    event_key=f"goal-milestone:{goal.id}:{percentage}",
                    title=f"{goal.name} reached {percentage}% of its target",
                    message=(
                        f"You have saved {goal.currency} {saved:.2f} toward "
                        f"your {goal.currency} {goal.target_amount:.2f} goal."
                    ),
                    notification_type="success",
                )

        db.commit()
        pending_push[current_user_id] = created

    # Push only after the notifications are safely stored, so a push never outruns its record.
    for push_user_id, notifications in pending_push.items():
        send_push(db, user_id=push_user_id, notifications=notifications)
    logger.info("Reminder cycle created %s notifications", created_count)
    return created_count
