from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.twin import (
    AffordRequest,
    AffordResponse,
    BacktestResponse,
    SafeToSpendResponse,
    SimulationResponse,
)
from app.services.twin import build_twin
from app.services.twin.backtest import run_backtest
from app.services.twin.decisions import afford, safe_to_spend
from app.services.twin.history import add_months, choose_currency
from app.services.twin.report import simulation_response

router = APIRouter(tags=["twin"])
Currency = Annotated[str | None, Query(pattern="^[A-Z]{3}$")]


def _check_currency(currency: str | None, currencies: list[str]) -> None:
    if currency is not None and currency not in currencies:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The requested currency is not present in your financial data.",
        )


@router.get("/api/twin/simulation", response_model=SimulationResponse)
def twin_simulation(
    months: Annotated[int, Query(ge=1, le=12)] = 12,
    currency: Currency = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SimulationResponse:
    history, simulation, currencies = build_twin(db, user_id=current_user.id, currency=currency, months=months)
    _check_currency(currency, currencies)
    return simulation_response(simulation, history, currencies=currencies, months=months)


# POST because the purchase details are a question, not a resource; nothing is stored.
@router.post("/api/twin/afford", response_model=AffordResponse)
def twin_afford(
    payload: AffordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AffordResponse:
    today = datetime.now(timezone.utc).date()
    if payload.date is not None and payload.date < today:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The purchase date cannot be in the past.")
    if payload.date is not None and payload.date > add_months(today, 12):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Pick a date within the next 12 months.")
    history, simulation, currencies = build_twin(db, user_id=current_user.id, currency=payload.currency, today=today)
    _check_currency(payload.currency, currencies)
    return afford(simulation, history, payload)


@router.get("/api/twin/safe-to-spend", response_model=SafeToSpendResponse)
def twin_safe_to_spend(
    currency: Currency = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SafeToSpendResponse:
    history, simulation, currencies = build_twin(db, user_id=current_user.id, currency=currency, months=3)
    _check_currency(currency, currencies)
    return safe_to_spend(simulation, history)


@router.get("/api/twin/backtest", response_model=BacktestResponse)
def twin_backtest(
    currency: Currency = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BacktestResponse:
    selected, currencies = choose_currency(db, user_id=current_user.id, currency=currency)
    _check_currency(currency, currencies)
    return run_backtest(db, user_id=current_user.id, currency=selected)
