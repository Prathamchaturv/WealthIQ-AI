from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_trusted_origin
from app.core.config import get_settings
from app.db.session import get_db
from app.models import AlertPreference, Notification, PushSubscription, User
from app.services.alerts import ALERT_TYPES, get_preferences, push_configured, send_push
from app.services.reminders import run_reminder_cycle

router = APIRouter(tags=["alerts"])
protected_mutation = [Depends(require_trusted_origin)]


class AlertPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bill_reminders: bool
    shortfall_warnings: bool
    budget_overruns: bool
    goal_milestones: bool
    other_insights: bool
    push_enabled: bool


class AlertPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bill_reminders: bool | None = None
    shortfall_warnings: bool | None = None
    budget_overruns: bool | None = None
    goal_milestones: bool | None = None
    other_insights: bool | None = None
    push_enabled: bool | None = None


class PushConfig(BaseModel):
    available: bool
    public_key: str | None
    subscriptions: int
    message: str


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")

    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscribe(BaseModel):
    model_config = ConfigDict(extra="ignore")  # browsers also send expirationTime

    endpoint: str = Field(max_length=1000)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def https_endpoint(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Push endpoint must be an https URL")
        return value


class PushUnsubscribe(BaseModel):
    model_config = ConfigDict(extra="ignore")

    endpoint: str = Field(max_length=1000)


class AlertRunResult(BaseModel):
    created: int
    pushed: int


def _preferences_out(preference: AlertPreference) -> AlertPreferences:
    return AlertPreferences(
        **{name: getattr(preference, name) for name in (*ALERT_TYPES, "push_enabled")}
    )


def _stored_preferences(db: Session, user_id) -> AlertPreference:
    preference = get_preferences(db, user_id=user_id)
    if preference not in db:
        db.add(preference)
    return preference


@router.get("/api/alerts/preferences", response_model=AlertPreferences)
def read_alert_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertPreferences:
    return _preferences_out(get_preferences(db, user_id=current_user.id))


@router.patch(
    "/api/alerts/preferences",
    response_model=AlertPreferences,
    dependencies=protected_mutation,
)
def update_alert_preferences(
    payload: AlertPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertPreferences:
    preference = _stored_preferences(db, current_user.id)
    for name, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(preference, name, value)
    db.commit()
    return _preferences_out(preference)


@router.get("/api/alerts/push/config", response_model=PushConfig)
def read_push_config(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PushConfig:
    count = len(
        list(db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == current_user.id)))
    )
    available = push_configured()
    return PushConfig(
        available=available,
        public_key=get_settings().vapid_public_key if available else None,
        subscriptions=count,
        message=(
            "Browser push is ready."
            if available
            else "Browser push is not set up on this server (VAPID keys missing). Alerts still appear in the app."
        ),
    )


@router.post(
    "/api/alerts/push/subscribe",
    response_model=PushConfig,
    dependencies=protected_mutation,
)
def subscribe_push(
    payload: PushSubscribe,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PushConfig:
    if not push_configured():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Browser push is not set up on this server.",
        )
    subscription = db.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint)
    )
    if subscription is None:
        subscription = PushSubscription(endpoint=payload.endpoint, user_id=current_user.id)
        db.add(subscription)
    # The same browser may have been used by another account before: it now belongs to this one.
    subscription.user_id = current_user.id
    subscription.p256dh = payload.keys.p256dh
    subscription.auth = payload.keys.auth
    subscription.failure_count = 0
    _stored_preferences(db, current_user.id).push_enabled = True
    db.commit()
    return read_push_config(current_user=current_user, db=db)


@router.post(
    "/api/alerts/push/unsubscribe",
    response_model=PushConfig,
    dependencies=protected_mutation,
)
def unsubscribe_push(
    payload: PushUnsubscribe,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PushConfig:
    subscription = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == payload.endpoint,
            PushSubscription.user_id == current_user.id,
        )
    )
    if subscription is not None:
        db.delete(subscription)
    db.commit()
    return read_push_config(current_user=current_user, db=db)


@router.post(
    "/api/alerts/push/test",
    response_model=AlertRunResult,
    dependencies=protected_mutation,
)
def send_test_push(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertRunResult:
    preference = get_preferences(db, user_id=current_user.id)
    if not push_configured() or not preference.push_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Turn on browser push first.",
        )
    # A test is not a stored notification, so it is never counted as an alert.
    test = Notification(
        user_id=current_user.id,
        title="WealthIQ test alert",
        message="Browser push is working. Real alerts will look like this.",
        notification_type="info",
        event_key=None,
    )
    result = send_push(db, user_id=current_user.id, notifications=[test])
    return AlertRunResult(created=0, pushed=result.sent)


@router.post(
    "/api/alerts/check",
    response_model=AlertRunResult,
    dependencies=protected_mutation,
)
def check_alerts_now(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertRunResult:
    """Run the alert cycle for the signed-in user now instead of waiting for the hourly run."""
    before = len(
        list(
            db.scalars(
                select(Notification.id).where(
                    Notification.user_id == current_user.id, Notification.pushed_at.is_not(None)
                )
            )
        )
    )
    created = run_reminder_cycle(db, user_id=current_user.id)
    after = len(
        list(
            db.scalars(
                select(Notification.id).where(
                    Notification.user_id == current_user.id, Notification.pushed_at.is_not(None)
                )
            )
        )
    )
    return AlertRunResult(created=created, pushed=after - before)
