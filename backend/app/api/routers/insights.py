from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_trusted_origin
from app.db.session import get_db
from app.models import Notification, User
from app.schemas.insights import (
    FinancialInsightResponse,
    NotificationCountResponse,
    NotificationListResponse,
    NotificationResponse,
)
from app.services.insights import generate_financial_insights

router = APIRouter(tags=["financial insights and notifications"])
protected_mutation = [Depends(require_trusted_origin)]


@router.get("/api/insights", response_model=list[FinancialInsightResponse])
def list_financial_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FinancialInsightResponse]:
    return generate_financial_insights(db, user_id=current_user.id)


@router.get("/api/notifications", response_model=NotificationListResponse)
def list_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    items = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        )
    )
    unread_count = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
    ) or 0
    return NotificationListResponse(
        items=[_notification_response(item) for item in items],
        unread_count=unread_count,
    )


@router.get(
    "/api/notifications/unread-count",
    response_model=NotificationCountResponse,
)
def get_unread_notification_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationCountResponse:
    unread_count = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
    ) or 0
    return NotificationCountResponse(unread_count=unread_count)


@router.patch(
    "/api/notifications/{notification_id}/read",
    response_model=NotificationResponse,
    dependencies=protected_mutation,
)
def mark_notification_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return _notification_response(notification)


@router.post(
    "/api/notifications/read-all",
    response_model=NotificationCountResponse,
    dependencies=protected_mutation,
)
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationCountResponse:
    db.execute(
        update(Notification)
        .where(
            Notification.user_id == current_user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    db.commit()
    return NotificationCountResponse(unread_count=0)


def _notification_response(notification: Notification) -> NotificationResponse:
    event_key = notification.event_key or ""
    if event_key.startswith(("bill-reminder:", "bill-overdue:")):
        related_page = "bills"
    elif event_key.startswith("goal-milestone:"):
        related_page = "goals"
    elif event_key.startswith("insight:"):
        insight_id = event_key.removeprefix("insight:")
        if insight_id.startswith("budget:"):
            related_page = "budgets"
        elif insight_id.startswith("bill:") or insight_id.startswith("subscription-review:"):
            related_page = "bills"
        elif insight_id.startswith(("cashflow-negative:", "bill-cashflow:")):
            related_page = "forecasts"
        elif insight_id.startswith("goal-pacing:"):
            related_page = "goals"
        elif insight_id.startswith("spending:"):
            related_page = "transactions"
        else:
            related_page = "insights"
    else:
        related_page = "insights"
    return NotificationResponse(
        id=notification.id,
        title=notification.title,
        message=notification.message,
        notification_type=notification.notification_type,
        is_read=notification.is_read,
        created_at=notification.created_at,
        related_page=related_page,
    )
